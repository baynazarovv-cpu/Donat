"""Opt-in YuPay delivery adapter. No purchases unless explicitly enabled."""
import json, os, re, uuid, urllib.error, urllib.request
from decimal import Decimal, InvalidOperation
from pathlib import Path

BASE="https://api.yupay.uz/merchant/v1"
ENABLED=os.getenv("AUTO_DELIVERY","0")=="1"
KEY=os.getenv("YUPAY_API_KEY","")
MAP_PATH=os.getenv("YUPAY_MAP_PATH","yupay-products.json")
MAX_COST=os.getenv("YUPAY_MAX_ORDER_USD","")

def call(path, payload=None):
    if not (ENABLED and KEY):
        raise RuntimeError("YuPay disabled")
    body=None if payload is None else json.dumps(payload).encode()
    req=urllib.request.Request(BASE+path,body,{"Authorization":"Bearer "+KEY,"Content-Type":"application/json"})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=12) as r:
        return json.load(r)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def read_supplier(path,timeout=12):
    """Only two read-only endpoints, even with purchases disabled."""
    if path not in ("/me", "/catalog"):
        raise ValueError("Read-only endpoint required")
    if not KEY:
        raise RuntimeError("YuPay key missing")
    req=urllib.request.Request(BASE+path, headers={"Authorization":"Bearer "+KEY,"Accept":"application/json"}, method="GET")
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=timeout) as r:
        return json.load(r)

def supplier_error(exc):
    """Identify documented failures without returning response bodies or credentials."""
    known={
        "ip_not_allowed":"IP manziliga ruxsat berilmagan",
        "merchant_frozen":"YuPay hisobida cheklov bor",
        "invalid_credentials":"API kalit yaroqsiz yoki bekor qilingan",
        "missing_credentials":"API kaliti qabul qilinmadi",
        "stale_timestamp":"Autentifikatsiya muddati xatosi",
    }
    try:
        data=json.loads(exc.read(16384))
        code=data.get("code") if isinstance(data,dict) else None
        if isinstance(code,str) and code in known: return known[code]+" ("+code+")"
        return "YuPay noma’lum JSON xato qaytardi"
    except (ValueError,TypeError,OSError,AttributeError):
        if exc.headers and (exc.headers.get("CF-Ray") or "cloudflare" in exc.headers.get("Server","").lower()):
            return "Cloudflare yoki tarmoq himoyasi so‘rovni rad etdi"
        return "API xato kodi kelmadi (JSON bo‘lmagan javob)"

def supplier_lines(data, query=""):
    """Render a bounded, searchable wholesale list without changing prices."""
    names=[]
    lines=[]
    for brand in data["brands"]:
        name=str(brand["name"])[:100]
        names.append(name)
        if not query:
            continue
        for product in brand["products"]:
            for sku in product["skus"]:
                label=" / ".join(dict.fromkeys((name,str(product["name"])[:100],str(sku["name"])[:100])))
                if query.casefold() not in label.casefold():
                    continue
                kind=sku["kind"]
                try:
                    value=Decimal(str(sku["price_usd"] if kind=="fixed" else sku["unit_price_usd"]))
                    if not value.is_finite() or value<=0: continue
                except (KeyError, InvalidOperation, ValueError): continue
                suffix=""
                if kind=="unit": suffix=f" / birlik ({sku.get('min_qty')}–{sku.get('max_qty')})"
                elif kind=="amount": suffix=f" / balans USD ({sku.get('min_amount_usd')}–{sku.get('max_amount_usd')})"
                elif kind!="fixed": continue
                stock=" — mavjud emas" if sku.get("stock")==0 else ""
                lines.append(f"{label}: ${value:f}{suffix}{stock}"[:450])
    if not query:
        return ["YuPay brendlari:"] + sorted(set(names)) + ["Qidirish: /supplier_catalog Free Fire"]
    return lines or ["Mos mahsulot topilmadi."]


def prepare(item, approved=None):
    """Build immutable order payload from an owner-reviewed private mapping."""
    try:
        entries=approved if approved is not None else json.loads(os.getenv("YUPAY_PRODUCTS_JSON") or Path(MAP_PATH).read_text())
        entry=entries[item["g"]+"|"+item["l"]]
        sku=str(uuid.UUID(entry["sku_id"]))
        price=Decimal(str(entry["expected_price"]))
        limit=Decimal(MAX_COST)
        if not price.is_finite() or not limit.is_finite() or price<=0 or price*Decimal("1.02")>limit:
            raise ValueError
        if entry.get("kind") not in ("fixed","unit","amount"): raise ValueError
        fields=entry["fields"]
        parts=item["id"].split(" / ")
        if not isinstance(fields,list) or len(fields)!=len(parts) or len(set(fields))!=len(fields) or any(not re.fullmatch(r"[a-z_][a-z0-9_]*",k) for k in fields):
            raise ValueError
        data=dict(zip(fields,parts))
        plan={"sku_id":sku,"expected_price":str(price),"fulfillment_data":data,"merchant_order_id":"donat-"+uuid.uuid4().hex}
        if entry["kind"]=="unit":
            quantity=entry["quantity"]
            if type(quantity) is not int or not 1<=quantity<=1000000: raise ValueError
            plan["quantity"]=quantity
        if entry["kind"]=="amount":
            amount=Decimal(str(entry["amount_usd"]))
            if not amount.is_finite() or amount<=0: raise ValueError
            plan["amount_usd"]=str(amount)
    except (KeyError,ValueError,TypeError,InvalidOperation,OSError):
        raise ValueError("Avtomatik yetkazish mahsuloti sozlanmagan.") from None
    # Verify account before taking payment for player-ID products. Other items
    # require an explicit owner-reviewed mapping allowing no validation.
    nickname=None
    if entry.get("brand"):
        try:
            check={"brand":entry["brand"],"player_id":data[entry["player_field"]]}
            if entry.get("server_field"): check["server_id"]=data[entry["server_field"]]
            result=call("/validate/player",check)
        except Exception:
            raise ValueError("ID tekshiruvi vaqtincha ishlamayapti.") from None
        if result.get("status")!="valid": raise ValueError("ID tasdiqlanmadi, tekshirib qayta urinib ko’ring.")
        nickname=result.get("name")
    elif entry.get("allow_without_validation") is not True:
        raise ValueError("ID tekshirish sozlanmagan.")
    return plan,nickname

def advance(plan):
    """Find any existing supplier order before submitting; same ID on every retry."""
    merchant=plan["merchant_order_id"]
    try:
        result=call("/orders/"+merchant)
    except urllib.error.HTTPError as exc:
        if exc.code!=404: raise
        if not funds_available(plan): return "failed",None
        result=call("/orders",plan)
        # The POST response does not contain the private delivery artifact.
        result=call("/orders/"+merchant)
    if result.get("merchant_order_id")!=merchant or result.get("sku_id")!=plan["sku_id"]:
        raise RuntimeError("Supplier order mismatch")
    state=result.get("status")
    if state=="failed": return "failed",None
    if state!="delivered": return "waiting",None
    delivery=result.get("delivery") or {}
    artifact=delivery.get("artifact") or {}
    if delivery.get("artifact_kind")=="topup_receipt" and artifact.get("status")=="completed":
        return "done",None
    if delivery.get("artifact_kind")=="voucher_code":
        codes=artifact.get("codes") or [artifact.get("code")]
        if isinstance(codes,list) and codes and all(isinstance(c,str) and c.strip() and len(c)<=500 for c in codes):
            message="\n".join(codes)
            if len(message)<=3000:return "done",message
    return "waiting",None

def candidates(data, products):
    """Review only. Do not assume a market or silently change denominations."""
    from decimal import ROUND_CEILING
    options={p["id"]:[] for p in products}
    groups={}
    for p in products: groups.setdefault(p["game"],[]).append(p)
    for b in data["brands"]:
        for prod in b["products"]:
            title=" ".join([b["name"],prod["name"],prod.get("slug","")]).lower().replace("-"," ")
            if any(k in title for k in ("voucher","gift card","ваучер","pin code")): continue
            for game,rows in groups.items():
                if game.lower() not in title and not (game.startswith("Telegram") and "telegram" in title): continue
                if game in ("Mobile Legends","PUBG Mobile","Free Fire") and "·" in b["name"] and not re.search("глобал|global|узбекистан|uzbekistan",title): continue
                for sku in prod["skus"]:
                    if sku.get("stock")==0: continue
                    name=sku["name"].lower()
                    kind=sku["kind"]
                    for p in rows:
                        label=p["label"]
                        n=label.split()[0]
                        extra={}
                        try:
                            if game=="Telegram Stars" and kind=="unit" and "star" in title+" "+name:
                                if not sku["min_qty"]<=int(n)<=sku["max_qty"]: continue
                                extra={"quantity":int(n)}
                            elif game=="Steam" and kind=="amount":
                                if not Decimal(sku["min_amount_usd"])<=Decimal(n)<=Decimal(sku["max_amount_usd"]): continue
                                extra={"amount_usd":n}
                            elif kind=="fixed":
                                if game=="Telegram Premium" and "premium" in title+" "+name:
                                    if not re.search(r"(?<!\d)"+n+r"\s*(мес|month|oy)",name): continue
                                elif game=="PUBG Mobile":
                                    if not re.fullmatch(n+r"\s*uc",name): continue
                                elif game in ("Free Fire","Mobile Legends"):
                                    if n.isdigit():
                                        match=re.fullmatch(n+r"\s*(?:diamonds?|алмаз\w*)(?:\s*\((\d+)\s*\+\s*(\d+)\))?",name)
                                        if not match or (match[1] and int(match[1])+int(match[2])!=int(n)): continue
                                    elif name not in ("weekly membership","weekly diamond pass","weekly pass"): continue
                                else: continue
                            else: continue
                            cost=Decimal(sku["price_usd"]) if not extra else (Decimal(sku["unit_price_usd"])*Decimal(n)).quantize(Decimal(".01"),rounding=ROUND_CEILING)
                            if not cost.is_finite() or cost<=0: continue
                            sku_id=str(uuid.UUID(sku["sku_id"]))
                        except (ValueError,TypeError,KeyError,InvalidOperation): continue
                        fields=[f["key"] for f in prod.get("required_fields",[]) if f.get("required",True)]
                        if not fields or any(k in title for k in ("exclusive","special topup","free fire max")): continue
                        if game=="Free Fire" and prod.get("slug")!="garena-free-fire-topup": continue
                        options[p["id"]].append(dict(sku_id=sku_id,expected_price=str(cost),kind=kind,fields=fields,
                            supplier_brand=b.get("slug",""),product=prod.get("slug",""),name=sku["name"],**extra))
    return options

def funds_available(plan, reserved=Decimal(0)):
    """Fail closed when the account, per-order cap or funds cannot be verified."""
    try:
        ceiling=Decimal(plan["expected_price"])*Decimal("1.02")
        limit=Decimal(MAX_COST)
        if not ENABLED or not limit.is_finite() or not ceiling.is_finite() or not 0<ceiling<=limit:
            return False
        profile=read_supplier("/me",timeout=3)
        balance=Decimal(profile["balance_usd"])
        return profile["status"]=="active" and balance.is_finite() and balance>=ceiling+reserved
    except Exception:
        return False

def draft_entry(game, choices):
    if len(choices)!=1: return None
    row=choices[0]
    fields={"PUBG Mobile":["player_id"],"Mobile Legends":["player_id","server"],
            "Free Fire":["player_id"],"Steam":["steam_login"],
            "Telegram Stars":["username"],"Telegram Premium":["username"]}[game]
    if sorted(row["fields"])!=sorted(fields): return None
    result={k:row[k] for k in ("sku_id","expected_price","kind","quantity","amount_usd") if k in row}
    result["fields"]=fields
    if game.startswith("Telegram"):
        # This exception only becomes effective for an explicitly approved snapshot.
        result["allow_without_validation"]=True
    else:
        if not row["supplier_brand"]: return None
        result.update(brand=row["supplier_brand"],player_field=fields[0])
        if len(fields)==2: result["server_field"]=fields[1]
    return result
