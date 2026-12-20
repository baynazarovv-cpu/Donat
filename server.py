"""Standalone web store, with Telegram polling for support and admin only."""
import http.server, json, logging, os, sqlite3, threading, time
from pathlib import Path
import bot
import webstore

ROOT=Path(__file__).resolve().parent
log=logging.getLogger("launcher")

def bot_worker():
    while True:
        try:
            bot.main()
        except (Exception,SystemExit) as exc:
            log.warning("Telegram worker stopped (%s); retrying in 30 seconds.",type(exc).__name__)
            time.sleep(30)

class Handler(http.server.BaseHTTPRequestHandler):
    def reply(self,status,body,content="application/json; charset=utf-8"):
        if isinstance(body,dict): body=json.dumps(body,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type",content)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Cache-Control","no-store")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path=self.path.split("?",1)[0]
        if path in ("/","/index.html"):
            self.reply(200,(ROOT/"index.html").read_bytes(),"text/html; charset=utf-8")
        elif path=="/api/catalog":
            try:
                # Do not read legacy Stars prices as UZS.
                if not Path(bot.DB).is_file(): raise sqlite3.Error()
                self.reply(200,{"currency":"UZS","enabled":webstore.ready(),"products":webstore.products(),"support":os.getenv("WEB_SUPPORT_EMAIL","")})
            except sqlite3.Error: self.reply(503,{"error":"catalog_unavailable"})
        elif path=="/health": self.reply(200,b"ok","text/plain")
        else: self.reply(404,{"error":"not_found"})

    def do_POST(self):
        if self.path not in ("/api/order","/api/status"): return self.reply(404,{"error":"not_found"})
        if "telegram" in self.headers.get("User-Agent","").lower():
            return self.reply(403,{"error":"Mustaqil brauzerda oching."})
        if self.headers.get("Sec-Fetch-Site") not in (None,"same-origin"):
            return self.reply(403,{"error":"not_allowed"})
        origin=self.headers.get("Origin")
        if origin and origin not in ("https://"+self.headers.get("Host",""),"http://"+self.headers.get("Host","")):
            return self.reply(403,{"error":"not_allowed"})
        try:
            size=int(self.headers.get("Content-Length","0"))
            if not 1<=size<=4096 or self.headers.get("Content-Type","").split(";")[0]!="application/json":
                raise ValueError("Buyurtma ma’lumoti noto‘g‘ri.")
            data=json.loads(self.rfile.read(size))
            if self.path=="/api/order":
                result=webstore.make_order(data)
            else:
                result=webstore.get_order(data.get("token")) if isinstance(data,dict) else None
                if result is None: return self.reply(404,{"error":"Buyurtma topilmadi."})
            self.reply(200,result)
        except (ValueError,TypeError) as exc:
            self.reply(400,{"error":str(exc)[:200]})
        except sqlite3.Error:
            self.reply(503,{"error":"Vaqtincha mavjud emas."})
    def log_message(self,*args): pass

if __name__=="__main__":
    logging.basicConfig(level=logging.INFO)
    bot.init()
    if bot.TOKEN and bot.ADMIN:
        threading.Thread(target=bot_worker,daemon=True).start()
    else:
        log.info("Web store ready; Telegram bot waiting for credentials.")
    log.info("Independent UZS store ready; live ordering %s.", "enabled" if webstore.ready() else "disabled")
    http.server.ThreadingHTTPServer(("0.0.0.0",int(os.getenv("PORT","8080"))),Handler).serve_forever()
