"""DonatShop24: Telegram polling, SQLite, manual payments and optional AI FAQ."""
import os, json, sqlite3, logging, time, urllib.request, urllib.error
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import fulfillment
import threading, hashlib

ROOT = Path(__file__).resolve().parent
DB = os.getenv("DB_PATH", str(ROOT / "donat.sqlite3"))
TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN = int(os.getenv("ADMIN_ID", "0"))
APP_URL = os.getenv("MINI_APP_URL", "")
AI_KEY = os.getenv("OPENAI_API_KEY", "")
AI_MODEL = os.getenv("OPENAI_MODEL", "")
TZ = ZoneInfo("Asia/Tashkent")
PRODUCTS = [
 ("Mobile Legends", "86 almaz",16000), ("Mobile Legends","172 almaz",32000), ("Mobile Legends","344 almaz",62000), ("Mobile Legends","Haftalik pass",28000),
 ("PUBG Mobile","60 UC",12000), ("PUBG Mobile","325 UC",58000), ("PUBG Mobile","660 UC",115000),
 ("Free Fire","100 almaz",13000), ("Free Fire","310 almaz",38000), ("Free Fire","Haftalik obuna",30000),
 ("Telegram Stars","50 Stars",12000), ("Telegram Stars","100 Stars",23000), ("Telegram Stars","500 Stars",110000),
 ("Telegram Premium","3 oy",190000), ("Telegram Premium","6 oy",250000), ("Telegram Premium","12 oy",430000),
 ("Steam","5 USD",68000), ("Steam","10 USD",132000), ("Steam","20 USD",260000),
]
STATUS = {"pending":"Tasdiqlash kutilmoqda","confirmed":"To’lov kutilmoqda","checkout":"To’lov jarayonda","paid":"To’langan","done":"Bajarilgan","cancelled":"Bekor qilingan","refunded":"Qaytarilgan","fulfilling":"Avtomatik yetkazilmoqda","delivery_failed":"Yetkazishda muammo"}
log = logging.getLogger("donat")

def connect():
    c = sqlite3.connect(DB, timeout=15)
    c.row_factory = sqlite3.Row
    return c

def init():
    with connect() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS supplier_drafts(digest TEXT PRIMARY KEY,mapping TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, game TEXT, label TEXT, price INTEGER NOT NULL CHECK(price>=0), UNIQUE(game,label));
        CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, items TEXT NOT NULL, total INTEGER NOT NULL, status TEXT NOT NULL, created TEXT NOT NULL, charge_id TEXT UNIQUE, paid_at TEXT, source TEXT UNIQUE);
        CREATE TABLE IF NOT EXISTS delivery_jobs(order_id INTEGER PRIMARY KEY, plan TEXT NOT NULL, nickname TEXT, last_try INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS report_delivery(day TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS help_limit(user_id INTEGER PRIMARY KEY, last_at INTEGER NOT NULL);
        """)
        c.executemany("INSERT OR IGNORE INTO products(game,label,price) VALUES(?,?,?)", [(g,l,0) for g,l,_ in PRODUCTS])

def now():
    return datetime.now(TZ).isoformat(timespec="seconds")

def money(n):
    return f"{n:,}".replace(",", " ") + " ⭐"

def catalog():
    with connect() as c:
        return c.execute("SELECT * FROM products ORDER BY id").fetchall()

def approved_snapshot(db):
    digest=os.getenv("YUPAY_APPROVED_SNAPSHOT","")
    if not digest: return None
    row=db.execute("SELECT mapping FROM supplier_drafts WHERE digest=?",(digest,)).fetchone()
    if not row or hashlib.sha256(row[0].encode()).hexdigest()!=digest:
        raise ValueError("Tasdiqlangan katalog topilmadi.")
    return json.loads(row[0])

def create_order(user_id, data, source):
    if not isinstance(data, dict) or not isinstance(data.get("items"), list) or not 1 <= len(data["items"]) <= 15:
        raise ValueError("1–15 ta mahsulot tanlang.")
    if fulfillment.ENABLED and len(data["items"])!=1: raise ValueError("Avtomatik yetkazish uchun har safar bitta mahsulot tanlang.")
    with connect() as c:
        existing = c.execute("SELECT * FROM orders WHERE source=?", (source,)).fetchone()
        if existing:
            return existing, False
        items, total = [], 0
        for item in data["items"]:
            if not isinstance(item, dict):
                raise ValueError("Mahsulot noto’g’ri.")
            g,l,target = (item.get(k) for k in ("g","l","id"))
            if not all(isinstance(x,str) and 0<len(x.strip())<=180 for x in (g,l,target)):
                raise ValueError("Mahsulot yoki ID noto’g’ri.")
            parts = target.split(" / ")
            if len(parts) != (2 if g == "Mobile Legends" else 1) or any(not p.strip() or len(p)>80 for p in parts):
                raise ValueError("O’yin ID ma’lumoti noto’g’ri.")
            p = c.execute("SELECT price FROM products WHERE game=? AND label=?", (g,l)).fetchone()
            if not p:
                raise ValueError("Mahsulot mavjud emas.")
            price = int(p["price"])
            if price <= 0: raise ValueError("Mahsulot narxi hali sozlanmagan.")
            items.append({"g":g,"l":l,"id":target.strip(),"p":price})
            total += price
        plan,nickname=(fulfillment.prepare(items[0],approved_snapshot(c)) if fulfillment.ENABLED else (None,None))
        cur = c.execute("INSERT INTO orders(user_id,items,total,status,created,source) VALUES(?,?,?,?,?,?)", (user_id,json.dumps(items,ensure_ascii=False),total,"pending",now(),source))
        if plan: c.execute("INSERT INTO delivery_jobs(order_id,plan,nickname) VALUES(?,?,?)",(cur.lastrowid,json.dumps(plan),nickname))
        return c.execute("SELECT * FROM orders WHERE id=?", (cur.lastrowid,)).fetchone(), True

def delivery_job(oid):
    with connect() as c: return c.execute("SELECT * FROM delivery_jobs WHERE order_id=?",(oid,)).fetchone()

def process_delivery():
    if not fulfillment.ENABLED: return
    with connect() as c:
        jobs=c.execute("SELECT j.*,o.user_id,o.status FROM delivery_jobs j JOIN orders o ON o.id=j.order_id WHERE o.status IN ('paid','fulfilling') AND j.last_try<=? ORDER BY j.last_try LIMIT 1",(int(time.time())-30,)).fetchall()
    for job in jobs:
        oid=job["order_id"]
        if job["status"]=="paid" and not transition(oid,"paid","fulfilling"): continue
        with connect() as c: c.execute("UPDATE delivery_jobs SET last_try=? WHERE order_id=?",(int(time.time()),oid))
        try:
            state,code=fulfillment.advance(json.loads(job["plan"]))
        except Exception as exc:
            log.warning("Yetkazish tekshiruvi #%s: %s",oid,type(exc).__name__)
            continue
        if state=="done":
            send(job["user_id"],f"#{oid} Buyurtma yetkazildi."+("\nSizning kodingiz: "+code if code else ""))
            if transition(oid,"fulfilling","done"): send(ADMIN,f"#{oid} avtomatik yetkazildi.")
        elif state=="failed" and transition(oid,"fulfilling","delivery_failed"):
            send(ADMIN,f"#{oid} ta’minotchida muvaffaqiyatsiz. Ta’minotchi kabinetida tekshiring; takroran sotib olmang.")
            send(job["user_id"],f"#{oid} yetkazishda muammo. Administrator tekshirmoqda. /paysupport {oid}")

def get_order(oid):
    with connect() as c:
        return c.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()

def transition(oid, expected, new, user_id=None):
    with connect() as c:
        sql = "UPDATE orders SET status=?"
        args = [new]
        if new == "paid":
            sql += ", paid_at=?"; args.append(now())
        sql += " WHERE id=? AND status=?"; args += [oid,expected]
        if user_id is not None:
            sql += " AND user_id=?"; args.append(user_id)
        return c.execute(sql,args).rowcount == 1

def request(url, payload, headers=None, timeout=35):
    h = {"Content-Type":"application/json", **(headers or {})}
    req = urllib.request.Request(url,json.dumps(payload).encode(),h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)

def tg(method, **data):
    result = request(f"https://api.telegram.org/bot{TOKEN}/{method}", data, timeout=40)
    if not result.get("ok"):
        raise RuntimeError("Telegram API xatosi")
    return result["result"]

PUBLIC_COMMANDS=[
    ("start","Do‘konni ochish"),
    ("catalog","Mahsulotlar va narxlar"),
    ("orders","Mening buyurtmalarim"),
    ("help","Yordam"),
    ("paysupport","To‘lov bo‘yicha yordam"),
]
ADMIN_COMMANDS=[
    ("admin","Admin boshqaruvi"),
    ("all","Barcha buyurtmalar"),
    ("report","Savdo hisoboti"),
    ("match","YuPay bilan mahsulotlarni solishtirish"),
    ("supplier","YuPay holati va balansi"),
    ("supplier_catalog","YuPay ulgurji katalogi"),
    ("price","Narx sozlash: ID va Stars"),
    ("done","Yetkazilgan buyurtmani belgilash"),
    ("refund","To‘lovni qaytarish: ID"),
    ("reply","Mijozga javob: ID va matn"),
]

def register_commands():
    # Scope the administration list to the configured owner's private chat.
    for scope,commands in (({"type":"all_private_chats"},PUBLIC_COMMANDS),
                           ({"type":"chat","chat_id":ADMIN},ADMIN_COMMANDS+PUBLIC_COMMANDS)):
        try:
            tg("setMyCommands",scope=scope,commands=[{"command":name,"description":desc} for name,desc in commands])
            log.info("Telegram buyruqlari sozlandi (%s)",scope["type"])
        except Exception as exc:
            log.warning("Buyruqlar menyusini sozlash xatosi (%s): %s",scope["type"],type(exc).__name__)

def send(chat, text, **extra):
    return tg("sendMessage",chat_id=chat,text=text[:4000],**extra)

def shop(chat):
    if not APP_URL:
        send(chat,"Do’kon havolasi hali sozlanmagan. /catalog orqali mahsulotlarni ko’ring.")
        return
    keyboard=[[{"text":"🛒 Do’kon","web_app":{"url":APP_URL}}],
              [{"text":"/catalog"},{"text":"/orders"},{"text":"/help"}]]
    if chat==ADMIN: keyboard.append([{"text":"/admin"}])
    send(chat,"DonatShop24’ga xush kelibsiz! Do’kon, buyurtmalar va yordam quyidagi menyuda.",reply_markup={"keyboard":keyboard,"resize_keyboard":True})

def summary(o):
    return f"#{o['id']} | {money(o['total'])} | {STATUS[o['status']]}"

def details(o):
    return summary(o)+"\n"+"\n".join(f"{i['g']} — {i['l']} — {i['id']} — {money(i['p'])}" for i in json.loads(o["items"]))

def list_orders(user=None):
    with connect() as c:
        if user is None:
            rows=c.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 25").fetchall()
        else:
            rows=c.execute("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 25",(user,)).fetchall()
    return "\n".join(summary(o) for o in rows) or "Buyurtmalar yo’q."

def report(prefix):
    with connect() as c:
        rows=c.execute("SELECT status, COUNT(*) n, SUM(total) t FROM orders WHERE substr(created,1,?)=? GROUP BY status",(len(prefix),prefix)).fetchall()
        paid=c.execute("SELECT count(*) n,COALESCE(sum(total),0) t FROM orders WHERE substr(paid_at,1,?)=?",(len(prefix),prefix)).fetchone()
    return "Hisobot: "+prefix+"\n"+("\n".join(f"{STATUS[r['status']]}: {r['n']} ta — {money(r['t'])}" for r in rows) or "Yangi buyurtma yo’q.")+f"\nYalpi tasdiqlangan to’lovlar (qaytarishdan oldin): {paid['n']} ta — {money(paid['t'])}"

def daily_report():
    current=datetime.now(TZ)
    if current.hour < 20: return
    day=current.date().isoformat()
    with connect() as c:
        if c.execute("SELECT 1 FROM report_delivery WHERE day=?",(day,)).fetchone(): return
    send(ADMIN,report(day))
    with connect() as c: c.execute("INSERT OR IGNORE INTO report_delivery VALUES(?)",(day,))

def faq(uid, question):
    fallback="Buyurtmalar: /orders. Narxlar: /catalog. Savolingizni administratorga yuborish uchun /help matn yozing."
    if not (AI_KEY and AI_MODEL): return fallback
    with connect() as c:
        last=c.execute("SELECT last_at FROM help_limit WHERE user_id=?",(uid,)).fetchone()
        t=int(time.time())
        if last and t-last[0]<30: return "Iltimos 30 soniya kuting."
        c.execute("INSERT OR REPLACE INTO help_limit VALUES(?,?)",(uid,t))
    prices="\n".join(f"{p['game']} {p['label']}: {money(p['price']) if p['price'] else 'hali sozlanmagan'}" for p in catalog())
    try:
        resp=request("https://api.openai.com/v1/responses",{"model":AI_MODEL,"instructions":"Sen DonatShop24 yordamchisisan. Faqat katalog, buyurtma tartibi va umumiy yordam haqida o'zbekcha javob ber. To'lov qabul qilinganini yoki mahsulot yetkazilganini tasdiqlama, narxni o'zgartirma, shaxsiy/parol/karta ma'lumotini so'rama. Noaniq bo'lsa /help ga yo'naltir. Katalog:\n"+prices,"input":question[:1000],"store":False,"max_output_tokens":300},{"Authorization":"Bearer "+AI_KEY},timeout=20)
        answer="".join(c.get("text","") for o in resp.get("output",[]) for c in o.get("content",[]) if c.get("type")=="output_text")
        return answer or fallback
    except Exception:
        log.warning("AI so’rovi muvaffaqiyatsiz"); return fallback

def handle(m):
    if m.get("chat",{}).get("type")!="private": return
    uid=m.get("from",{}).get("id")
    if not isinstance(uid,int): return
    text=m.get("text","").strip()
    if "web_app_data" in m:
        try:
            raw=m["web_app_data"]["data"]
            if len(raw.encode())>4096: raise ValueError("Savat juda katta.")
            o,new=create_order(uid,json.loads(raw),f"{uid}:{m['message_id']}")
        except json.JSONDecodeError: send(uid,"Savat ma’lumoti noto’g’ri."); return
        except ValueError as exc: send(uid,"Buyurtma qabul qilinmadi: "+str(exc)[:180]); return
        except (KeyError,TypeError): send(uid,"Buyurtma qabul qilinmadi. Savatni tekshiring."); return
        job=delivery_job(o["id"])
        name=("\nTekshirilgan akkaunt: "+str(job["nickname"])[:100]) if job and job["nickname"] else ""
        send(uid,details(o)+name+f"\nJoriy narxni tasdiqlash: /confirm {o['id']}\nBekor qilish: /cancel {o['id']}")
        if new: send(ADMIN,"Yangi buyurtma:\n"+details(o))
        return
    if "successful_payment" in m:
        payment=m["successful_payment"]
        try: oid=int(payment["invoice_payload"].removeprefix("donat:"))
        except (ValueError,KeyError): send(ADMIN,"Noma’lum to’lov: tekshiring."); return
        with connect() as c:
            changed=c.execute("UPDATE orders SET status='paid',paid_at=?,charge_id=? WHERE id=? AND user_id=? AND status='checkout' AND total=? AND ?='XTR' AND charge_id IS NULL",(now(),payment["telegram_payment_charge_id"],oid,uid,payment["total_amount"],payment["currency"])).rowcount
        if changed:
            send(uid,summary(get_order(oid))+"\nTo’lov qabul qilindi. "+("Avtomatik yetkazish navbatga qo’yildi." if delivery_job(oid) else "Yetkazish administrator tomonidan bajariladi."))
            send(ADMIN,"To’langan buyurtma:\n"+details(get_order(oid))+("\nAvtomatik yetkazish navbatda." if delivery_job(oid) else f"\nYetkazilgandan keyin /done {oid}"))
        else:
            o=get_order(oid)
            if not o or o["charge_id"]!=payment["telegram_payment_charge_id"]: send(ADMIN,f"To’lov nomuvofiqligi #{oid}: qo’lda tekshiring.")
        return
    args=text.split(); cmd=args[0].split("@")[0].lower() if args else ""
    if cmd=="/start": shop(uid)
    elif cmd=="/catalog": send(uid,"\n".join(f"{p['id']}. {p['game']} {p['label']} — "+(money(p["price"]) if p["price"] else "sozlanmagan") for p in catalog()))
    elif cmd=="/orders": send(uid,list_orders(uid))
    elif cmd=="/confirm" and len(args)==2 and args[1].isdigit():
        oid=int(args[1])
        o=get_order(oid)
        if not o or o["user_id"]!=uid or o["status"] not in ("pending","confirmed"):
            send(uid,"Buyurtma topilmadi yoki holati mos emas."); return
        if fulfillment.ENABLED != bool(delivery_job(oid)):
            send(uid,"Yetkazish rejimi o’zgargan. Administratorga murojaat qiling."); return
        if not ready_for_payment(o):
            send(uid,"Narx yoki yetkazish imkoniyati o‘zgardi. To‘lov ochilmadi. /help"); return
        if o["status"]=="pending" and not transition(oid,"pending","confirmed",uid):
            send(uid,"Buyurtma holati o’zgardi."); return
        tg("sendInvoice",chat_id=uid,title=f"DonatShop24 #{oid}",description="Raqamli mahsulot buyurtmasi; "+("avtomatik yetkazish" if delivery_job(oid) else "qo’lda yetkazish"),payload=f"donat:{oid}",currency="XTR",provider_token="",prices=[{"label":"Buyurtma","amount":o["total"]}])
    elif cmd=="/cancel" and len(args)==2 and args[1].isdigit():
        oid=int(args[1])
        if transition(oid,"pending","cancelled",uid): send(uid,"Bekor qilindi.")
        else: send(uid,"Bekor qilish uchun administratorga murojaat qiling.")
    elif cmd in ("/help","/paysupport"):
        q=text.partition(" ")[2].strip()
        if q: send(ADMIN,f"Yordam so’rovi | ID {uid}\n{q[:1500]}"); send(uid,"Savolingiz administratorga yuborildi.")
        else: send(uid,"/help Savolingiz shaklida yozing. To’lov muammosi bo’lsa /paysupport va buyurtma raqamini yozing.")
    elif uid==ADMIN and cmd=="/admin":
        send(uid,"ADMIN BOSHQARUVI\n\nBuyurtmalar\n/all — barcha buyurtmalar\n/done ID — qo‘lda yakunlash\n/refund ID — to‘lovni qaytarish\n\nMoliyaviy hisobot\n/report day — bugun\n/report month — oy bo‘yicha\n/price ID NARX — Stars narxini sozlash\n\nYuPay\n/match — mahsulotlarni solishtirish\n/supplier — holat va balans\n/supplier_catalog NOM — ulgurji narxlar\n\nMijozlar\n/reply USER_ID matn — javob yuborish\n\nXaridor menyusi: /start")
    elif cmd in ("/supplier","/supplier_catalog","/match"):
        if uid!=ADMIN or m.get("chat",{}).get("type")!="private":
            return
        if not fulfillment.KEY:
            send(uid,"YuPay API kaliti sozlanmagan."); return
        if not fulfillment.KEY.startswith("ypk_") or any(c.isspace() for c in fulfillment.KEY):
            send(uid,"YuPay API kalit formati noto‘g‘ri: faqat kalitning o‘zini kiriting."); return
        try:
            if cmd=="/match":
                rows=catalog()
                options=fulfillment.candidates(fulfillment.read_supplier("/catalog"),rows)
                draft={}
                lines=["YuPay • dastlabki moslik (USD). Xarid va narxlar o‘zgarmadi."]
                with connect() as db:
                    db.execute("CREATE TABLE IF NOT EXISTS supplier_review(product_id INTEGER PRIMARY KEY, options TEXT, updated TEXT)")
                    for p in rows:
                        choices=options[p["id"]]
                        entry=fulfillment.draft_entry(p["game"],choices)
                        if entry: draft[p["game"]+"|"+p["label"]]=entry
                        db.execute("INSERT OR REPLACE INTO supplier_review VALUES(?,?,?)",(p["id"],json.dumps(choices),now()))
                        title=f"{p['id']}. {p['game']} {p['label']}"
                        if not choices: lines.append(title+" — moslik topilmadi"); continue
                        for option in choices[:3]:
                            lines.append(title+" — $"+option["expected_price"]+" "+option["product"][:50]+" "+option["name"][:50]+" ("+", ".join(option["fields"])+")")
                        if len(choices)>3: lines.append(f"Yana {len(choices)-3} variant")
                    if draft:
                        mapping=json.dumps(draft,sort_keys=True)
                        digest=hashlib.sha256(mapping.encode()).hexdigest()
                        db.execute("INSERT OR IGNORE INTO supplier_drafts VALUES(?,?)",(digest,mapping))
                        lines.append(f"Yopiq qoralama: {len(draft)}/{len(rows)}. Tasdiqlash uchun ID: {digest}")
                        lines.append("Telegram mahsulotlarida username egasini alohida tekshiring.")
                message=""
                for line in lines:
                    if len(message)+len(line)>3200:
                        send(uid,message); message=""
                    message+=line+"\n"
                if message: send(uid,message)
            elif cmd=="/supplier":
                profile=fulfillment.read_supplier("/me")
                balance=fulfillment.Decimal(str(profile["balance_usd"]))
                if not balance.is_finite(): raise ValueError
                status={"active":"faol","frozen":"bloklangan"}.get(profile["status"],"noma’lum")
                send(uid,f"YuPay ulandi. Hisob: {status}. Balans: ${balance:f}.\nAvtomatik xarid: "+("YOQILGAN" if fulfillment.ENABLED else "O‘CHIRILGAN")+"\nUlgurji ro‘yxat: /supplier_catalog")
            else:
                query=" ".join(args[1:])[:100]
                lines=fulfillment.supplier_lines(fulfillment.read_supplier("/catalog"),query)
                message="YuPay ulgurji katalogi (USD). Xarid qilinmadi.\n"
                for line in lines:
                    if len(message)+len(line)>3500:
                        send(uid,message); message=""
                    message+=line+"\n"
                if message: send(uid,message)
        except urllib.error.HTTPError as exc:
            send(uid,f"YuPay o‘qish xatosi: HTTP {exc.code}. {fulfillment.supplier_error(exc)}.")
        except Exception:
            send(uid,"YuPay javobini o‘qib bo‘lmadi. Keyinroq qayta urinib ko‘ring.")
    elif uid==ADMIN and cmd=="/all": send(uid,list_orders())
    elif uid==ADMIN and cmd=="/report": send(uid,report(now()[:7] if len(args)>1 and args[1]=="month" else now()[:10]))
    elif uid==ADMIN and cmd=="/done" and len(args)==2 and args[1].isdigit():
        oid=int(args[1])
        if delivery_job(oid): send(uid,"Avtomatik buyurtmani qo’lda bajarilgan deb belgilab bo’lmaydi."); return
        if transition(oid,"paid","done"):
            o=get_order(oid); send(o["user_id"],summary(o)); send(uid,"Bajarildi: "+summary(o))
        else: send(uid,"Holat mos emas yoki buyurtma topilmadi.")
    elif uid==ADMIN and cmd=="/refund" and len(args)==2 and args[1].isdigit():
        oid=int(args[1]); o=get_order(oid)
        if not o or o["status"]!="paid" or not o["charge_id"] or delivery_job(oid):
            send(uid,"Faqat to’langan, qo’lda yetkaziladigan buyurtma qaytariladi. Avtomatik buyurtma qo’lda yarashtiriladi."); return
        if tg("refundStarPayment",user_id=o["user_id"],telegram_payment_charge_id=o["charge_id"]):
            transition(oid,"paid","refunded")
            send(o["user_id"],f"#{oid} to’lovi qaytarildi."); send(uid,"To’lov qaytarildi.")
    elif uid==ADMIN and cmd=="/price" and len(args)==3 and all(x.isdigit() for x in args[1:]):
        pid,price=map(int,args[1:])
        if not 1<=price<=100000: send(uid,"Narx noto’g’ri."); return
        with connect() as c: count=c.execute("UPDATE products SET price=? WHERE id=?",(price,pid)).rowcount
        send(uid,"Stars narxi yangilandi." if count else "Mahsulot topilmadi.")
    elif uid==ADMIN and cmd=="/reply" and len(args)>=3 and args[1].isdigit():
        send(int(args[1]),"Administrator: "+text.split(maxsplit=2)[2]); send(uid,"Yuborildi.")
    elif text: send(uid,faq(uid,text))

def ready_for_payment(o):
    with connect() as db:
        for item in json.loads(o["items"]):
            current=db.execute("SELECT price FROM products WHERE game=? AND label=?",(item["g"],item["l"])).fetchone()
            if not current or current["price"]<=0 or current["price"]!=item["p"]: return False
        if not fulfillment.ENABLED: return not delivery_job(o["id"])
        job=delivery_job(o["id"])
        if not job: return False
        pending=db.execute("SELECT plan FROM delivery_jobs JOIN orders ON orders.id=delivery_jobs.order_id WHERE orders.status IN ('checkout','paid','fulfilling')").fetchall()
    reserved=sum(fulfillment.Decimal(json.loads(row["plan"])["expected_price"])*fulfillment.Decimal("1.02") for row in pending)
    return fulfillment.funds_available(json.loads(job["plan"]),reserved)

def checkout(q):
    oid=None
    try:
        if q["invoice_payload"].startswith("donat:"): oid=int(q["invoice_payload"][6:])
        o=get_order(oid)
        ok=bool(o and o["user_id"]==q["from"]["id"] and o["status"]=="confirmed" and q["currency"]=="XTR" and q["total_amount"]==o["total"] and fulfillment.ENABLED==bool(delivery_job(oid)))
    except (KeyError,ValueError,TypeError): ok=False
    if ok: ok=ready_for_payment(o)
    if ok: ok=transition(oid,"confirmed","checkout",q["from"]["id"])
    kwargs={"pre_checkout_query_id":q["id"],"ok":ok}
    if not ok: kwargs["error_message"]="Buyurtma holati, narxi yoki yetkazish imkoniyati o‘zgardi."
    tg("answerPreCheckoutQuery",**kwargs)

def main():
    if fulfillment.ENABLED and not (fulfillment.KEY and fulfillment.MAX_COST): raise SystemExit("YuPay maxfiy kaliti va xarajat limiti talab qilinadi.")
    if not TOKEN or not ADMIN: raise SystemExit("BOT_TOKEN va ADMIN_ID sozlanishi kerak.")
    if APP_URL and not APP_URL.startswith("https://"): raise SystemExit("MINI_APP_URL HTTPS bo’lishi kerak.")
    logging.basicConfig(level=logging.INFO)
    init()
    info=tg("getMe")
    log.info("Bot ishga tushdi: @%s",info.get("username"))
    register_commands()
    def delivery_loop():
        while True:
            try: process_delivery()
            except Exception as exc: log.warning("Yetkazish xatosi: %s",type(exc).__name__)
            time.sleep(3)
    if fulfillment.ENABLED: threading.Thread(target=delivery_loop,daemon=True).start()
    offset=None
    while True:
        try:
            try: daily_report()
            except Exception: log.warning("Kunlik hisobot yuborilmadi")
            params={"timeout":25,"allowed_updates":["message","pre_checkout_query"]}
            if offset is not None: params["offset"]=offset
            for u in tg("getUpdates",**params):
                try:
                    if "pre_checkout_query" in u: checkout(u["pre_checkout_query"])
                    else: handle(u.get("message",{}))
                except Exception as exc: log.error("Update ishlanmadi: %s",type(exc).__name__)
                offset=u["update_id"]+1
        except Exception as exc:
            log.warning("Telegram ulanish xatosi: %s",type(exc).__name__); time.sleep(5)

if __name__=="__main__": main()
