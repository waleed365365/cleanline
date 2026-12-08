"""Local preview of the hosted build with the same URL rules as firebase.json.   python deploy/hosted/serve_local.py [port]"""
import http.server
import sys
from pathlib import Path

PUBLIC = Path(__file__).resolve().parent / "public"
ROUTES = {"/": "/index.html", "/analysis": "/index.html", "/shop": "/shop.html"}


class H(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(PUBLIC), **k)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ROUTES:
            self.path = ROUTES[path]
        super().do_GET()


http.server.ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 8765), H).serve_forever()
