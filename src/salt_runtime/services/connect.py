"""Explicitly route local software integrations by product and allowed method."""
from hashlib import sha256
import inspect
import json
from pathlib import Path
import re
import sqlite3

from ..errors import ExecutionError
from ..shield.validation import _object, integer
from .storage import ConflictError, _name


def _bind(app, request, allowed):
    if type(request) is not dict or set(request) - {"method", "params"}:
        raise ValueError("Expected method and params.")
    method, params = request.get("method"), request.get("params", {})
    if not isinstance(method, str) or method not in allowed or type(params) is not dict:
        raise ValueError("Unknown or disabled method.")
    # Only allow reviewed catalog entries. Never resolve attributes from unregistered input.
    if method == "catalog":
        return lambda: {m: d for m, d in app.catalog().items() if m in allowed}, params
    owner, _, action = method.rpartition(".")
    target = getattr(getattr(app, owner) if owner else app, action)
    inspect.signature(target).bind(**params)
    return target, params


def dispatch(app, request, allowed=None):
    allowed = frozenset(app.catalog()).intersection(allowed if allowed is not None else app.catalog())
    target, params = _bind(app, request, allowed)
    return target(**params)


def _result(call):
    try:
        return {"result": call()}
    except ConflictError:
        code = "conflict"
    except (ValueError, TypeError, RecursionError):
        code = "invalid_request"
    except (sqlite3.Error, OSError):
        code = "storage_error"
    except ExecutionError as exc:
        if exc.code == "batch_rejected":
            return {"error": exc.code, "issue": exc.counts}
        code = exc.code
    return {"error": code}


def batch(app, requests, allowed=None):
    """Ordered independent calls. Per-call failures do not undo successful calls."""
    if type(requests) is not list or not 1 <= len(requests) <= 20:
        raise ValueError("Supply 1 to 20 requests.")
    replies, available = [], 8 * 1024**2
    for request in requests:
        reply = _result(lambda: dispatch(app, request, allowed))
        size = len(json.dumps(reply))
        if size > available:
            # Do not repeat any effects already committed by this call.
            reply = {"error": "response_limit"}
        else:
            available -= size
        replies.append(reply)
    return replies


class Connect:
    """Local product registry. Trusted host code owns all paths and permissions."""

    def __init__(self):
        self._products = {}

    def register(self, product, folder, *, methods=None):
        from . import SALT
        if not isinstance(product, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,47}", product):
            raise ValueError("Invalid product name.")
        if product in self._products or len(self._products) >= 64:
            raise ValueError("Duplicate product or registry full.")
        if not folder:
            raise ValueError("Choose a product directory.")
        root = Path(folder).resolve()
        if any(root == other.folder for other, _ in self._products.values()):
            raise ValueError("Products must use distinct directories.")
        catalog = SALT.catalog()
        if methods is None:
            methods = list(catalog)
        if type(methods) is not list or not all(type(m) is str and m in catalog for m in methods):
            raise ValueError("Unknown service method.")
        self._products[product] = SALT(root), frozenset(methods) | {"catalog"}
        return self

    @classmethod
    def load(cls, path):
        path = Path(path).resolve()
        with path.open("rb") as stream:
            raw = stream.read(65537)
        if len(raw) > 65536:
            raise ValueError("Project config too large.")
        doc = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_object)
        if (type(doc) is not dict or set(doc) != {"version", "products"} or
                type(doc["version"]) is not int or doc["version"] != 1 or
                type(doc["products"]) is not dict or not doc["products"]):
            raise ValueError("Invalid project config.")
        result = cls()
        for name, entry in doc["products"].items():
            if (type(entry) is not dict or set(entry) != {"folder", "methods"}
                    or type(entry["folder"]) is not str or not entry["folder"]
                    or type(entry["methods"]) is not list):
                raise ValueError("Specify a local folder and method list for each product.")
            root = (path.parent / entry["folder"]).resolve()
            if path.parent not in root.parents or Path(entry["folder"]).is_absolute():
                raise ValueError("Use a directory under the project.")
            result.register(name, root, methods=entry["methods"])
        return result

    def _lookup(self, product):
        if not isinstance(product, str) or product not in self._products:
            raise ValueError("Unregistered product.")
        return self._products[product]

    def call(self, product, method, **params):
        app, allowed = self._lookup(product)
        return dispatch(app, dict(method=method, params=params), allowed)

    def batch(self, product, requests):
        app, allowed = self._lookup(product)
        return batch(app, requests, allowed)

    def pipeline(self, product, plan, inputs=None, *, dry_run=False):
        from .pipeline import run
        app, allowed = self._lookup(product)
        return run(app, allowed, plan, inputs, dry_run=dry_run)

    def consume(self, product, topic, plan, *, limit=1):
        """Host-only, single consumer. Stop at the first unsuccessful event."""
        _name(topic)
        integer("limit", limit, high=10)
        _, methods = self._lookup(product)
        if not {"events.pending", "events.ack"} <= methods:
            raise ValueError("Missing consumer permissions.")
        self.pipeline(product, plan, dry_run=True)
        for step in plan["steps"]:
            method = step["method"]
            if method in ("events.ack", "events.publish_many"):
                raise ValueError("The consumer owns acknowledgements and batch delivery.")
            if method == "events.publish":
                dest = step["params"]["topic"]
                if not isinstance(dest, str) or dest == topic:
                    raise ValueError("Choose a different, fixed output topic.")
        pending = self.call(product, "events.pending", topic=topic, limit=limit)
        done = 0
        for event in pending:
            if type(event["payload"]) is not dict:
                return dict(ok=False, acknowledged=done, error="expected_object")
            result = self.pipeline(product, plan, event["payload"])
            if not result["ok"]:
                return dict(ok=False, acknowledged=done, error=result["error"],
                            failed_step=result["failed_step"])
            if not self.call(product, "events.ack", event_id=event["event_id"]):
                return dict(ok=False, acknowledged=done, error="competing_consumer")
            done += 1
        return dict(ok=True, acknowledged=done)

    def monitor(self, *, verify=False, pending_limit=100):
        return {p: self.call(p, "monitor.snapshot", verify=verify, pending_limit=pending_limit)
                for p, (_, methods) in self._products.items() if "monitor.snapshot" in methods}

    def permissions(self):
        """Return configured methods for every product, even when monitoring is disabled."""
        return {name: sorted(methods) for name, (_, methods) in self._products.items()}

    def _route(self, source, destination, topic, limit):
        _name(topic)
        integer("limit", limit, high=50)
        if source == destination or topic.startswith("relay/"):
            raise ValueError("Choose another product and an original topic.")
        new_topic = _name("relay/" + source + "/" + topic)
        origin, methods = self._lookup(source)
        target, receiving = self._lookup(destination)
        if not {"events.pending", "events.ack"} <= methods or "events.publish_many" not in receiving:
            raise ValueError("Missing relay permissions.")
        return origin, target, new_topic

    def preview_relay(self, source, destination, topic, *, limit=10):
        """Check routing permissions and count the next batch without reserving it."""
        origin, _, new_topic = self._route(source, destination, topic, limit)
        count = origin.events._preview_pending(topic, limit)
        return dict(source=source, destination=destination, destination_topic=new_topic,
                    limit=limit, ready=count)

    def relay(self, source, destination, topic, *, limit=10):
        """Host-only. Relay one topic to a different product and acknowledge after commit."""
        origin, target, new_topic = self._route(source, destination, topic, limit)
        pending = origin.events.pending(topic=topic, limit=limit)
        if not pending:
            return dict(delivered=0, created=0, acknowledged=0)
        items = []
        for row in pending:
            token = json.dumps([source, row["event_id"]], separators=(",", ":"))
            items.append(dict(topic=new_topic, event_id="relay:" + sha256(token.encode()).hexdigest(),
                              payload=row["payload"]))
        receipts = target.events.publish_many(items)
        acked = origin.events._ack_many([row["event_id"] for row in pending])
        return dict(delivered=len(items), created=sum(r["created"] for r in receipts),
                    acknowledged=acked)
