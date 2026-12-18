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
    with urllib.request.urlopen(req,timeout=12) as r:
        return json.load(r)

def prepare(item):
    """Build immutable order payload from an owner-reviewed private mapping."""
    try:
        entries=json.loads(os.getenv("YUPAY_PRODUCTS_JSON") or Path(MAP_PATH).read_text())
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
