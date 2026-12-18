import json, os, tempfile, unittest
from unittest.mock import patch
import bot, fulfillment as f
from pathlib import Path

class Review(unittest.TestCase):
    def test_read_only(self):
        sku=dict(sku_id="11111111-1111-4111-8111-111111111111",kind="unit",name="Stars",unit_price_usd="0.012345",min_qty=50,max_qty=100)
        data={"brands":[{"name":"Telegram Stars","products":[{"name":"Stars","skus":[sku]}]}]}
        with tempfile.TemporaryDirectory() as tmp, patch.object(bot,"DB",tmp+"/db"),patch.object(bot,"ADMIN",10),patch.object(f,"KEY","ypk_test"),patch.object(f,"read_supplier",return_value=data) as read,patch.object(f,"call") as buy,patch.object(bot,"send") as send:
            bot.init()
            for uid in (11,10): bot.handle({"chat":{"type":"private"},"from":{"id":uid},"text":"/match"})
            read.assert_called_once_with("/catalog")
            buy.assert_not_called()
            self.assertIn("$0.62",send.call_args.args[1])
            self.assertTrue(all(p["price"]==0 for p in bot.catalog()))
            with bot.connect() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM supplier_review").fetchone()[0],19)
                self.assertEqual(db.execute("SELECT options FROM supplier_review WHERE product_id=13").fetchone()[0],"[]")
    def test_simulated_purchase(self):
        sku="11111111-1111-4111-8111-111111111111"
        mapping={"PUBG Mobile|60 UC":dict(sku_id=sku,expected_price="1.00",fields=["player_id"],brand="pubg-mobile",player_field="player_id",kind="fixed")}
        with tempfile.TemporaryDirectory() as tmp,patch.object(bot,"DB",tmp+"/db"),patch.dict(os.environ,{"YUPAY_PRODUCTS_JSON":json.dumps(mapping)}),patch.object(f,"ENABLED",True),patch.object(f,"MAX_COST","2"),patch.object(f,"call") as api,patch.object(bot,"tg",return_value=True):
            bot.init()
            with bot.connect() as db: db.execute("UPDATE products SET price=100 WHERE id=5")
            api.return_value={"status":"valid","name":"Test"}
            order,_=bot.create_order(10,{"items":[dict(g="PUBG Mobile",l="60 UC",id="12345678")]},"test")
            oid=order["id"]
            plan=json.loads(bot.delivery_job(oid)["plan"])
            bot.process_delivery()
            self.assertEqual(api.call_count,1)
            m={"chat":{"type":"private"},"from":{"id":10}}
            bot.handle(dict(m,text=f"/confirm {oid}"))
            payment=dict(invoice_payload=f"donat:{oid}",currency="XTR",total_amount=100)
            bot.checkout(dict(payment,id="test",**{"from":m["from"]}))
            bot.handle(dict(m,successful_payment=dict(payment,telegram_payment_charge_id="test")))
            api.side_effect=[f.urllib.error.HTTPError("test",404,"",{},None),{},dict(plan,status="delivered",delivery={"artifact_kind":"topup_receipt","artifact":{"status":"completed"}})]
            bot.process_delivery();bot.process_delivery()
            self.assertEqual(bot.get_order(oid)["status"],"done")
            self.assertEqual(sum(c.args[0]=="/orders" for c in api.call_args_list),1)
