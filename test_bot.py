import tempfile, unittest, json
from unittest.mock import patch
from pathlib import Path
import bot

class ShopTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.old=bot.DB
        bot.DB=str(Path(self.tmp.name)/"test.db")
        bot.init()
        self.payload={"items":[{"g":"Free Fire","l":"100 almaz","id":"123456","p":1}]}
    def tearDown(self):
        bot.DB=self.old
        self.tmp.cleanup()
    def price(self):
        with bot.connect() as c:
            c.execute("UPDATE products SET price=25 WHERE game='Free Fire' AND label='100 almaz'")
    def test_disabled_without_price(self):
        with self.assertRaises(ValueError): bot.create_order(10,self.payload,"a")
    def test_price_and_dedup(self):
        self.price()
        o,new=bot.create_order(10,self.payload,"a")
        self.assertEqual(o["total"],25)
        self.assertTrue(new)
        self.assertEqual(bot.create_order(10,self.payload,"a")[0]["id"],o["id"])
        self.assertFalse(bot.create_order(10,self.payload,"a")[1])
    def test_owner_and_transitions(self):
        self.price()
        o,_=bot.create_order(10,self.payload,"a")
        self.assertFalse(bot.transition(o["id"],"pending","confirmed",11))
        self.assertTrue(bot.transition(o["id"],"pending","confirmed",10))
        self.assertFalse(bot.transition(o["id"],"pending","cancelled",10))
    def test_checkout_and_payment(self):
        self.price()
        o,_=bot.create_order(10,self.payload,"a"); oid=o["id"]
        bot.transition(oid,"pending","confirmed",10)
        q={"id":"query","invoice_payload":f"donat:{oid}","from":{"id":10},"currency":"XTR","total_amount":1}
        with patch.object(bot,"tg") as api:
            bot.checkout(q); self.assertFalse(api.call_args.kwargs["ok"])
            q["total_amount"]=25
            bot.checkout(q); self.assertFalse(api.call_args.kwargs["ok"])
            bot.checkout(q); self.assertFalse(api.call_args.kwargs["ok"])
        # A legacy order already authorized before deployment can still be reconciled.
        self.assertTrue(bot.transition(oid,"confirmed","checkout",10))
        m={"chat":{"type":"private"},"from":{"id":10},"successful_payment":{"invoice_payload":f"donat:{oid}","currency":"XTR","total_amount":25,"telegram_payment_charge_id":"charge"}}
        with patch.object(bot,"send"):
            bot.handle(m); bot.handle(m)
        self.assertEqual(bot.get_order(oid)["status"],"paid")
        self.assertEqual(bot.get_order(oid)["charge_id"],"charge")
        self.assertIn("25",bot.report(bot.now()[:10]))
    def test_supplier_admin_only(self):
        with patch.object(bot,"ADMIN",10),patch.object(bot.fulfillment,"KEY","ypk_test"),patch.object(bot.fulfillment,"read_supplier",return_value={"balance_usd":"0.00","status":"active"}) as api,patch.object(bot,"send") as send:
            bot.handle({"from":{"id":11},"chat":{"type":"private"},"text":"/supplier"})
            bot.handle({"from":{"id":10},"chat":{"type":"group"},"text":"/supplier"})
            api.assert_not_called()
            bot.handle({"from":{"id":10},"chat":{"type":"private"},"text":"/supplier"})
            api.assert_called_once_with("/me")
            self.assertIn("$0.00",send.call_args.args[1])
    def test_commands_are_scoped(self):
        with patch.object(bot,"ADMIN",10),patch.object(bot,"tg") as api:
            bot.register_commands()
            calls=[c.kwargs for c in api.call_args_list]
            self.assertEqual(len(calls),2)
            self.assertEqual(calls[0]["scope"],{"type":"all_private_chats"})
            self.assertNotIn("admin",[c["command"] for c in calls[0]["commands"]])
            self.assertEqual(calls[1]["scope"],{"type":"chat","chat_id":10})
            self.assertIn("admin",[c["command"] for c in calls[1]["commands"]])
    def test_private_admin_keyboard(self):
        with patch.object(bot,"ADMIN",10),patch.object(bot,"APP_URL","https://example.test"),patch.object(bot,"send") as send:
            bot.shop(11)
            self.assertNotIn("/admin",[b["text"] for row in send.call_args.kwargs["reply_markup"]["keyboard"] for b in row])
            bot.shop(10)
            self.assertIn("/admin",[b["text"] for row in send.call_args.kwargs["reply_markup"]["keyboard"] for b in row])
if __name__=="__main__": unittest.main()
