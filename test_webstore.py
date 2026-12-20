import os, tempfile, unittest, secrets, json, threading
from unittest.mock import patch
from urllib.request import Request,urlopen
from urllib.error import HTTPError
import bot, webstore, server

class WebStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=patch.object(bot,"DB",self.tmp.name+"/db");self.db.start()
        self.env=patch.dict(os.environ,{"WEB_STORE_ENABLED":"0","WEB_PAYMENT_INSTRUCTIONS":"","WEB_SUPPORT_EMAIL":""});self.env.start()
        bot.init()
        self.payload={"product_id":5,"target":"12345678","price":12000,"request_id":secrets.token_hex(32)}
    def tearDown(self):
        self.env.stop();self.db.stop();self.tmp.cleanup()
    def enable(self):
        # Synthetic local-only data, no real credentials or transactions.
        os.environ.update(WEB_STORE_ENABLED="1",WEB_PAYMENT_INSTRUCTIONS="Test only",WEB_SUPPORT_EMAIL="test@example.invalid")
    def test_closed_and_price_validation(self):
        self.assertEqual(len(webstore.products()),19)
        self.assertTrue(all(p["price"]==0 for p in webstore.products()))
        with self.assertRaises(ValueError): webstore.make_order(self.payload)
        self.enable()
        with self.assertRaises(ValueError): webstore.make_order(self.payload)
        webstore.set_price(5,13000)
        with self.assertRaises(ValueError): webstore.make_order(self.payload)
    def test_order_lifecycle_and_idempotency(self):
        self.enable();webstore.set_price(5,12000)
        o=webstore.make_order(self.payload)
        self.assertEqual(o["status"],"pending")
        self.assertEqual(webstore.make_order(self.payload),o)
        self.assertIsNone(webstore.get_order(secrets.token_hex(32)))
        self.assertFalse(webstore.mark_done(o["id"]))
        self.assertFalse(webstore.mark_paid(o["id"],1,"test-ref"))
        self.assertTrue(webstore.mark_paid(o["id"],12000,"test-ref"))
        self.assertFalse(webstore.mark_paid(o["id"],12000,"test-ref"))
        self.assertFalse(webstore.cancel(o["id"]))
        self.assertTrue(webstore.mark_done(o["id"],"Test delivery"))
        status=webstore.get_order(o["token"])
        self.assertEqual(status["status"],"done");self.assertEqual(status["delivery_note"],"Test delivery")
        self.assertNotIn("payment_ref",status)
        self.assertEqual(status["instructions"],"")
        with bot.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM orders").fetchone()[0],0)
            self.assertEqual(db.execute("SELECT count(*) FROM delivery_jobs").fetchone()[0],0)
    def test_duplicate_payment_reference(self):
        self.enable();webstore.set_price(5,12000)
        o=webstore.make_order(self.payload)
        other=webstore.make_order(dict(self.payload,request_id=secrets.token_hex(32)))
        self.assertTrue(webstore.mark_paid(o["id"],12000,"test-ref"))
        self.assertFalse(webstore.mark_paid(other["id"],12000,"test-ref"))
    def test_tg_no_checkout_or_nonadmin_mutations(self):
        with patch.object(bot,"ADMIN",10),patch.object(bot,"tg") as api,patch.object(bot,"send"):
            bot.handle({"from":{"id":11},"chat":{"type":"private"},"text":"/webprice 5 12000"})
            bot.handle({"from":{"id":11},"chat":{"type":"private"},"text":"/confirm 1"})
            bot.handle({"from":{"id":11},"chat":{"type":"private"},"web_app_data":{"data":"{}"}})
            bot.checkout({"id":"test"})
            api.assert_called_once()
            self.assertFalse(api.call_args.kwargs["ok"])
        self.assertTrue(all(p["price"]==0 for p in webstore.products()))
    def test_http_safe_disabled_and_enabled(self):
        http=server.http.server.ThreadingHTTPServer(("127.0.0.1",0),server.Handler)
        t=threading.Thread(target=http.serve_forever,daemon=True);t.start()
        url="http://127.0.0.1:"+str(http.server_port)
        def post(path,data,headers=None):
            return json.load(urlopen(Request(url+path,json.dumps(data).encode(),{"Content-Type":"application/json",**(headers or {})})))
        try:
            with self.assertRaises(HTTPError) as e: post("/api/order",self.payload)
            self.assertEqual(e.exception.code,400)
            self.enable();webstore.set_price(5,12000)
            with self.assertRaises(HTTPError) as e: post("/api/order",self.payload,{"User-Agent":"Telegram"})
            self.assertEqual(e.exception.code,403)
            with self.assertRaises(HTTPError) as e: post("/api/order",self.payload,{"Origin":"https://test.invalid"})
            self.assertEqual(e.exception.code,403)
            o=post("/api/order",self.payload)
            self.assertEqual(post("/api/status",{"token":o["token"]})["status"],"pending")
            with urlopen(url+"/") as res: self.assertIn("UZS",res.read().decode())
        finally: http.shutdown();http.server_close();t.join()
