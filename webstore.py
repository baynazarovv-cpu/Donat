"""Independent UZS storefront. Never initiates charges or supplier purchases."""
import os
import re
from datetime import datetime, timezone
import bot

STATUS = {"pending":"To‘lov kutilmoqda", "paid":"To‘lov tasdiqlangan", "done":"Yetkazilgan", "cancelled":"Bekor qilingan", "refunded":"Qaytarilgan"}

def setup(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS web_prices(product_id INTEGER PRIMARY KEY REFERENCES products(id), price INTEGER NOT NULL CHECK(price>=0));
    CREATE TABLE IF NOT EXISTS web_orders(
        id INTEGER PRIMARY KEY, token TEXT UNIQUE NOT NULL, product_id INTEGER NOT NULL,
        game TEXT NOT NULL, label TEXT NOT NULL, target TEXT NOT NULL, total INTEGER NOT NULL CHECK(total>0),
        status TEXT NOT NULL DEFAULT 'pending', created TEXT NOT NULL, payment_ref TEXT UNIQUE,
        paid_at TEXT, finished_at TEXT, instructions TEXT NOT NULL, alerted INTEGER NOT NULL DEFAULT 0, delivery_note TEXT NOT NULL DEFAULT '');
    """)

def ready():
    return (os.getenv("WEB_STORE_ENABLED") == "1"
            and bool(os.getenv("WEB_PAYMENT_INSTRUCTIONS","").strip())
            and bool(os.getenv("WEB_SUPPORT_EMAIL","").strip()))

def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def money(n):
    return f"{n:,}".replace(","," ")+" so‘m"

def products():
    with bot.connect() as db:
        return [dict(row) for row in db.execute(
            "SELECT p.id,p.game,p.label,COALESCE(w.price,0) AS price FROM products p LEFT JOIN web_prices w ON p.id=w.product_id ORDER BY p.id")]

def set_price(pid, price):
    if type(price) is not int or not 0 <= price <= 100000000:
        raise ValueError("Narx so‘mda butun son bo‘lishi kerak.")
    with bot.connect() as db:
        if not db.execute("SELECT 1 FROM products WHERE id=?",(pid,)).fetchone(): return False
        db.execute("INSERT OR REPLACE INTO web_prices VALUES (?,?)",(pid,price))
    return True

def public(row):
    return {k:row[k] for k in ("id","token","game","label","target","total","status","created")} | {"instructions":row["instructions"] if row["status"]=="pending" else "", "status_label":STATUS[row["status"]], "delivery_note":row["delivery_note"] if row["status"]=="done" else ""}

def make_order(data):
    if not ready(): raise ValueError("Buyurtma va to‘lov hali ochilmagan.")
    if not isinstance(data,dict) or set(data)!={"product_id","target","price","request_id"}: raise ValueError("Buyurtma ma’lumoti noto‘g‘ri.")
    pid, target, price, token = (data[k] for k in ("product_id","target","price","request_id"))
    if (type(pid) is not int or type(price) is not int or not isinstance(target,str)
        or not isinstance(token,str) or not re.fullmatch(r"[a-f0-9]{64}",token)):
        raise ValueError("Buyurtma ma’lumoti noto‘g‘ri.")
    target=target.strip()
    if not 1<=len(target)<=120 or any(not ch.isprintable() for ch in target):
        raise ValueError("O‘yin ID yoki foydalanuvchi nomini tekshiring.")
    with bot.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        old=db.execute("SELECT * FROM web_orders WHERE token=?",(token,)).fetchone()
        if old:
            if (old["product_id"],old["target"],old["total"])!=(pid,target,price):
                raise ValueError("Buyurtma kaliti allaqachon ishlatilgan.")
            return public(old)
        p=db.execute("SELECT p.id,p.game,p.label,w.price FROM products p JOIN web_prices w ON p.id=w.product_id WHERE p.id=?",(pid,)).fetchone()
        if not p or p["price"]<=0 or p["price"]!=price: raise ValueError("Mahsulot narxi mavjud emas yoki o‘zgargan.")
        if p["game"]=="Mobile Legends" and not re.fullmatch(r"[0-9]{1,20}\s*/\s*[0-9]{1,12}",target):
            raise ValueError("Mobile Legends ID / server ID kiriting.")
        if p["game"] in ("PUBG Mobile","Free Fire") and not re.fullmatch(r"[0-9]{1,25}",target):
            raise ValueError("Raqamli o‘yin ID kiriting.")
        # Bound spam and notification volume; never initiates a payment.
        if db.execute("SELECT count(*) FROM web_orders WHERE julianday('now')-julianday(created)<1.0/1440").fetchone()[0]>=8:
            raise ValueError("Hozir buyurtmalar ko‘p. Bir daqiqadan keyin urinib ko‘ring.")
        c=db.execute("INSERT INTO web_orders(token,product_id,game,label,target,total,created,instructions) VALUES (?,?,?,?,?,?,?,?)",
            (token,pid,p["game"],p["label"],target,p["price"],stamp(),os.environ["WEB_PAYMENT_INSTRUCTIONS"].strip()[:1500]))
        row=db.execute("SELECT * FROM web_orders WHERE id=?",(c.lastrowid,)).fetchone()
        return public(row)

def get_order(token):
    if not isinstance(token,str) or not re.fullmatch(r"[a-f0-9]{64}",token): return None
    with bot.connect() as db:
        row=db.execute("SELECT * FROM web_orders WHERE token=?",(token,)).fetchone()
        return public(row) if row else None

def admin_orders():
    with bot.connect() as db:
        return db.execute("SELECT * FROM web_orders ORDER BY id DESC LIMIT 20").fetchall()

def describe(row):
    return f"W{row['id']} | {row['game']} {row['label']} | {money(row['total'])} | {STATUS[row['status']]}\nID: {row['target']}"

def mark_paid(oid,amount,reference):
    # Explicit admin action only, after checking merchant bank/processor records.
    if not re.fullmatch(r"[A-Za-z0-9._:-]{3,100}",reference): return False
    with bot.connect() as db:
        try:
            return bool(db.execute("UPDATE web_orders SET status='paid',payment_ref=?,paid_at=? WHERE id=? AND status='pending' AND total=?",
                                   (reference,stamp(),oid,amount)).rowcount)
        except bot.sqlite3.IntegrityError: return False

def mark_done(oid,note=""):
    if len(note)>500: return False
    with bot.connect() as db:
        return bool(db.execute("UPDATE web_orders SET status='done',finished_at=?,delivery_note=? WHERE id=? AND status='paid'",(stamp(),note,oid)).rowcount)

def cancel(oid):
    with bot.connect() as db:
        return bool(db.execute("UPDATE web_orders SET status='cancelled',finished_at=? WHERE id=? AND status='pending'",(stamp(),oid)).rowcount)

def alert_admin():
    # One small, retryable notification batch. No payment link or buyer token.
    with bot.connect() as db:
        rows=db.execute("SELECT id FROM web_orders WHERE alerted=0 ORDER BY id LIMIT 8").fetchall()
    if not rows: return
    bot.send(bot.ADMIN,"Mustaqil sayt: "+str(len(rows))+" ta yangi buyurtma. /weborders orqali tekshiring.")
    with bot.connect() as db:
        db.executemany("UPDATE web_orders SET alerted=1 WHERE id=?",[(r["id"],) for r in rows])
