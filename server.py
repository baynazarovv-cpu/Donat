"""Serve only the Mini App; start Telegram polling when credentials are set."""
import http.server, json, logging, os, sqlite3, threading, time
from pathlib import Path
from contextlib import closing

ROOT=Path(__file__).resolve().parent
log=logging.getLogger("launcher")

def bot_worker():
    while True:
        try:
            import bot
            bot.main()
        except (Exception,SystemExit) as exc:
            log.warning("Telegram worker stopped (%s); retrying in 30 seconds.",type(exc).__name__)
            time.sleep(30)

def public_catalog():
    # Read-only connection and explicit columns; never expose order/user data.
    uri=Path(os.getenv("DB_PATH",str(ROOT/"donat.sqlite3"))).resolve().as_uri()+"?mode=ro"
    with closing(sqlite3.connect(uri,uri=True,timeout=5)) as connection:
        return [{"game":game,"label":label,"price":price}
                for game,label,price in connection.execute("SELECT game,label,price FROM products ORDER BY id")]

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        status=200
        path=self.path.split("?",1)[0]
        if path in ("/","/index.html"):
            body=(ROOT/"index.html").read_bytes()
            content="text/html; charset=utf-8"
        elif path=="/api/catalog":
            content="application/json; charset=utf-8"
            try: body=json.dumps({"currency":"XTR","products":public_catalog()},ensure_ascii=False).encode()
            except sqlite3.Error:
                status=503
                body=b'{"error":"catalog_unavailable"}'
        elif path=="/health":
            body=b"ok";content="text/plain"
        else:
            self.send_error(404);return
        self.send_response(status)
        self.send_header("Content-Type",content)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("X-Content-Type-Options","nosniff")
        if path in ("/api/catalog","/","/index.html"): self.send_header("Cache-Control","no-store")
        self.end_headers();self.wfile.write(body)
    def log_message(self,*args): pass

if __name__=="__main__":
    logging.basicConfig(level=logging.INFO)
    if os.getenv("BOT_TOKEN") and os.getenv("ADMIN_ID"):
        threading.Thread(target=bot_worker,daemon=True).start()
    else:
        log.info("Mini App ready; Telegram bot waiting for BOT_TOKEN and ADMIN_ID.")
    http.server.ThreadingHTTPServer(("0.0.0.0",int(os.getenv("PORT","8080"))),Handler).serve_forever()
