"""Serve only the Mini App; start Telegram polling when credentials are set."""
import http.server, logging, os, threading, time
from pathlib import Path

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

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.split("?",1)[0] in ("/","/index.html"):
            body=(ROOT/"index.html").read_bytes()
            content="text/html; charset=utf-8"
        elif self.path=="/health":
            body=b"ok";content="text/plain"
        else:
            self.send_error(404);return
        self.send_response(200)
        self.send_header("Content-Type",content)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("X-Content-Type-Options","nosniff")
        self.end_headers();self.wfile.write(body)
    def log_message(self,*args): pass

if __name__=="__main__":
    logging.basicConfig(level=logging.INFO)
    if os.getenv("BOT_TOKEN") and os.getenv("ADMIN_ID"):
        threading.Thread(target=bot_worker,daemon=True).start()
    else:
        log.info("Mini App ready; Telegram bot waiting for BOT_TOKEN and ADMIN_ID.")
    http.server.ThreadingHTTPServer(("0.0.0.0",int(os.getenv("PORT","8080"))),Handler).serve_forever()
