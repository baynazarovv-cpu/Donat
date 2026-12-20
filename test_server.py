import json, os, tempfile, threading, unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen
from urllib.error import HTTPError
import bot, server, webstore

class PublicCatalogTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=str(Path(self.temp.name)/"catalog.db")
        self.db=patch.object(bot,"DB",self.path)
        self.env=patch.dict(os.environ,{"DB_PATH":self.path})
        self.db.start(); self.env.start()
        self.http=server.http.server.ThreadingHTTPServer(("127.0.0.1",0),server.Handler)
        self.thread=threading.Thread(target=self.http.serve_forever,daemon=True)
        self.thread.start()
        self.url="http://127.0.0.1:"+str(self.http.server_port)
    def tearDown(self):
        self.http.shutdown(); self.http.server_close(); self.thread.join()
        self.env.stop(); self.db.stop(); self.temp.cleanup()
    def test_catalog_reads_current_prices_only(self):
        bot.init()
        with urlopen(self.url+"/api/catalog") as response:
            data=json.load(response)
            self.assertEqual(response.headers["Cache-Control"],"no-store")
        self.assertEqual(data["currency"],"UZS")
        self.assertEqual(len(data["products"]),19)
        self.assertTrue(all(p["price"]==0 and set(p)=={"id","game","label","price"} for p in data["products"]))
        with bot.connect() as c:
            c.execute("UPDATE products SET price=25 WHERE id=1")
        with urlopen(self.url+"/api/catalog") as response:
            self.assertEqual(json.load(response)["products"][0]["price"],0)
        webstore.set_price(1,25000)
        with urlopen(self.url+"/api/catalog") as response:
            self.assertEqual(json.load(response)["products"][0]["price"],25000)
        with self.assertRaises(HTTPError) as result:
            urlopen(self.url+"/api/orders")
        self.assertEqual(result.exception.code,404)
    def test_catalog_unavailable_does_not_create_db(self):
        with self.assertRaises(HTTPError) as result:
            urlopen(self.url+"/api/catalog")
        self.assertEqual(result.exception.code,503)
        self.assertFalse(Path(self.path).exists())

if __name__=="__main__": unittest.main()
