"""Local webhook delivery and status endpoints, separate from Studio administration."""
import base64
import hmac
import json
import re
import secrets
import sqlite3

from ..services.automate import _inputs, LIMIT
from ..services.connectors import InboxFull, KEY
from ..services.storage import ConflictError

_ENDPOINT = re.compile(r"/v1/inboxes/([A-Za-z][A-Za-z0-9_-]{0,47})(?:/([A-Za-z0-9_.-]{1,96}))?")


def _token(server, name):
    return hmac.digest(server.token.encode(), ("inbox/"+name).encode(), "sha256").hex()


def manage(server, body):
    engine = server.automate
    name = body.get("name")
    if body.get("action") == "credentials":
        if not isinstance(name, str) or "inbox" not in engine.view(name):
            raise ValueError("Select an inbox.")
        return dict(url="http://"+server.host+"/v1/inboxes/"+name, token=_token(server, name))
    if body.get("action") == "upload":
        content = base64.b64decode(body["content"], validate=True)
        result = engine.connectors.upload(name, body["filename"], content)
        return dict(engine.view(name), delivery=result)
    return engine.request(body)


def webhook(handler):
    headers, send, server = handler.headers, handler.send, handler.server
    path = _ENDPOINT.fullmatch(handler.path)
    if not path or headers.get("Host") != server.host or "Origin" in headers:
        return send(403, {"error": "forbidden"})
    name, key = path.groups()
    auth = ("Bearer " + _token(server, name)).encode()
    if not secrets.compare_digest(headers.get("Authorization", "").encode(), auth):
        return send(403, {"error": "forbidden"})
    connector = server.automate.connectors
    try:
        if handler.command == "GET":
            if not key or not KEY.fullmatch(key):
                return send(400, {"error": "missing_delivery_id"})
            return send(200, connector.receipt(name, "api."+key))
        if (key or headers.get_content_type() != "application/json" or "Transfer-Encoding" in headers
                or len(headers.get_all("Content-Length", [])) != 1
                or len(headers.get_all("Idempotency-Key", [])) != 1):
            return send(400, {"error": "send_json_and_idempotency_key"})
        size = int(headers["Content-Length"])
        if not 0 < size <= LIMIT:
            return send(413, {"error": "size_limit"})
        raw = handler.rfile.read(size)
        if len(raw) != size:
            return send(400, {"error": "incomplete_request"})
        reply = connector.submit(name, headers["Idempotency-Key"], json.loads(_inputs(raw)))
        return send(202 if reply["created"] else 200, reply)
    except KeyError:
        return send(404, {"error": "unknown_delivery"})
    except ConflictError:
        return send(409, {"error": "delivery_id_conflict"})
    except InboxFull:
        return send(429, {"error": "inbox_full"})
    except (ValueError, RecursionError, TypeError):
        return send(400, {"error": "invalid_delivery"})
    except (sqlite3.Error, OSError):
        return send(503, {"error": "storage_unavailable"})
