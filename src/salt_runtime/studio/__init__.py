"""Loopback-only SALT Studio. No third-party assets or network services."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import threading
from ..services.automate import Automate

import sqlite3
from ..store import StoreError
from .model import Studio
from .builder import Builder
from . import home, sales
from .inbox import manage, webhook
from ..shield.validation import _object, _float, _structure
from ..errors import InvalidWorkload

ASSETS = {"/": ("index.html", "text/html"), "/studio.css": ("studio.css", "text/css"),
          "/studio.js": ("studio.js", "text/javascript"),
          "/sales": ("sales.html", "text/html"),
          "/sales.js": ("sales.js", "text/javascript"),
          "/sales.css": ("sales.css", "text/css"),
          "/home": ("home.html", "text/html"),
          "/home.css": ("home.css", "text/css"),
          "/home.js": ("home.js", "text/javascript"),
          "/builder": ("builder.html", "text/html"),
          "/builder.css": ("builder.css", "text/css"),
          "/builder.js": ("builder.js", "text/javascript")}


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
        if self.path.startswith("/v1/inboxes/"):
            return webhook(self)
        if self.headers.get("Host") != self.server.host or self.path not in ASSETS:
            return self.send(404, {})
        filename, mime = ASSETS[self.path]
        self.send(200, Path(__file__).with_name(filename).read_bytes(), mime)

    def do_POST(self):
        if self.path.startswith("/v1/inboxes/"):
            return webhook(self)
        if (self.headers.get("Host") != self.server.host or
                self.headers.get("Origin") != "http://" + self.server.host or
                self.headers.get("Content-Type") != "application/json" or
                not secrets.compare_digest(self.headers.get("Authorization", "").encode(),
                                           ("Bearer "+self.server.token).encode())):
            return self.send(403, {"error": "Open the current Studio link from your terminal."})
        model = self.server.model
        try:
            size = int(self.headers.get("Content-Length", "-1"))
            if self.path in ("/pipeline", "/automate", "/sales"):
                if not 0 < size <= 512 * 1024:
                    return self.send(400, {"error": "Keep the request under 512 KiB."})
                try:
                    raw = self.rfile.read(size)
                    _structure(raw)
                    request = json.loads(raw, object_pairs_hook=_object, parse_float=_float,
                                         parse_constant=_float)
                    if type(request) is not dict:
                        raise ValueError("Expected a workflow request.")
                    if self.path == "/sales":
                        return self.send(200, sales.request(request))
                    if self.path == "/automate":
                        return self.send(200, manage(self.server, request))
                    return self.send(200, self.server.builder.request(request))
                except (ValueError, TypeError) as exc:
                    return self.send(400, {"error": str(exc)[:240]})
            if not 0 <= size <= (1600000 if self.path == "/save" else 4096):
                raise ValueError
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError
            if self.path == "/home":
                if data == {"action": "catalog"}:
                    return self.send(200, home.catalog())
                if set(data) != {"action", "task"} or not isinstance(data["task"], str):
                    raise ValueError
                if data["action"] == "starter":
                    return self.send(200, home.starter(data["task"]), "application/zip")
                if data["action"] == "run":
                    return self.send(200, home.run(data["task"]))
                raise ValueError
            if self.path == "/ask":
                from ..ask import ask
                try:
                    reply = ask(data["question"])
                except (KeyError, ValueError):
                    return self.send(400, {"error": "Enter one question of 1 to 320 characters."})
                return self.send(200, reply)
            if self.path == "/view":
                return self.send(200, model.view(data.get("offset", 0)))
            if self.path == "/edit":
                return self.send(200, {"text": model.edit(data["name"])})
            if self.path == "/save":
                model.files.save(data["name"], data["text"])
                return self.send(201, {})
            if self.path == "/history":
                return self.send(200, model.files.recent())
            if self.path == "/backups":
                return self.send(200, model.files.backups())
            if self.path == "/backup":
                return self.send(201, {"name": model.snapshot()})
            if self.path == "/restore":
                if not isinstance(data["name"], str):
                    raise ValueError
                return self.send(201, {"name": model.snapshot(data["name"])})
            if self.path in ("/run", "/benchmark"):
                model.start(data["name"], data["workers"], data["batch"],
                            benchmark=self.path == "/benchmark")
            elif self.path == "/retry":
                model.retry(data["attempt"])
            elif self.path == "/stop":
                model.cancel()
            else:
                return self.send(404, {})
            self.send(202, {})
        except InvalidWorkload as exc:
            self.send(400, {"error": str(exc)})
        except FileExistsError:
            self.send(409, {"error": "Name already exists. Choose a new filename."})
        except FileNotFoundError:
            self.send(404, {"error": "File unavailable. Run a workload before creating a backup."})
        except (StoreError, sqlite3.Error):
            self.send(409, {"error": "Database verification failed. No copy created."})
        except (KeyError, TypeError, ValueError, RecursionError):
            self.send(400, {"error": "Check the selected file, running job and settings."})
        except OSError:
            self.send(503, {"error": "Local storage unavailable."})


def serve(model, port=0):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.host = "127.0.0.1:" + str(server.server_port)
    server.token = secrets.token_urlsafe(32)
    server.model = model
    server.builder = Builder(model.files)
    server.automate = Automate(model.files.folder)
    return server


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", default=".", help="Trusted local workload directory")
    parser.add_argument("--db", default="studio.db")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--open", action="store_true", help="Open the local URL in your browser")
    page = parser.add_mutually_exclusive_group()
    page.add_argument("--home", action="store_true", help="Open SALT Home")
    page.add_argument("--builder", action="store_true", help="Open the visual workflow builder")
    args = parser.parse_args()
    try:
        model = Studio(args.folder, args.db)
        server = serve(model, args.port)
    except (ValueError, OSError, OverflowError):
        parser.error("Check folder, database and loopback port")
    with server:
        start = "home" if args.home else "builder" if args.builder else ""
        url = f"http://{server.host}/{start}#{server.token}"
        print("Open " + url, flush=True)
        if args.open:
            import webbrowser
            webbrowser.open(url)
        stop = threading.Event()
        worker = threading.Thread(target=server.automate.worker, args=(stop,), name="SALT Automate")
        worker.start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            model.cancel()
            if model.thread:
                model.thread.join()
        finally:
            stop.set()
            worker.join()
