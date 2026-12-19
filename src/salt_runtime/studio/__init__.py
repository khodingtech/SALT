"""Loopback-only SALT Studio. No third-party assets or network services."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets

from .model import Studio
from ..errors import InvalidWorkload

ASSETS = {"/": ("index.html", "text/html"), "/studio.css": ("studio.css", "text/css"),
          "/studio.js": ("studio.js", "text/javascript")}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def send(self, code, body, mime="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime+"; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; "
                         "object-src 'none'; base-uri 'none'; form-action 'none'")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host or self.path not in ASSETS:
            return self.send(404, {})
        filename, mime = ASSETS[self.path]
        self.send(200, Path(__file__).with_name(filename).read_bytes(), mime)

    def do_POST(self):
        if (self.headers.get("Host") != self.server.host or
                self.headers.get("Origin") != "http://" + self.server.host or
                self.headers.get("Content-Type") != "application/json" or
                not secrets.compare_digest(self.headers.get("Authorization", "").encode(),
                                           ("Bearer "+self.server.token).encode())):
            return self.send(403, {"error": "Open the current Studio link from your terminal."})
        model = self.server.model
        try:
            size = int(self.headers.get("Content-Length", "-1"))
            if not 0 <= size <= 4096:
                raise ValueError
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError
            if self.path == "/view":
                return self.send(200, model.view(data.get("offset", 0)))
            if self.path == "/run":
                model.start(data["name"], data["workers"], data["batch"])
            elif self.path == "/stop":
                model.cancel()
            else:
                return self.send(404, {})
            self.send(202, {})
        except InvalidWorkload:
            self.send(400, {"error": "Workload exceeds the file size limit."})
        except (KeyError, TypeError, ValueError, RecursionError):
            self.send(400, {"error": "Check the selected file, running job and settings."})
        except OSError:
            self.send(503, {"error": "Local storage unavailable."})


def serve(model, port=0):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.host = "127.0.0.1:" + str(server.server_port)
    server.token = secrets.token_urlsafe(32)
    server.model = model
    return server


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", default=".", help="Trusted local workload directory")
    parser.add_argument("--db", default="studio.db")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--open", action="store_true", help="Open the local URL in your browser")
    args = parser.parse_args()
    try:
        model = Studio(args.folder, args.db)
        server = serve(model, args.port)
    except (ValueError, OSError, OverflowError):
        parser.error("Check folder, database and loopback port")
    with server:
        url = f"http://{server.host}/#{server.token}"
        print("Open " + url, flush=True)
        if args.open:
            import webbrowser
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            model.cancel()
            if model.thread:
                model.thread.join()
