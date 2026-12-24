"""One UTF-8 JSON request on stdin, one reply on stdout. No network listener."""
import argparse
import inspect
import json
import sqlite3
import sys

from . import SALT, ConflictError
from ..errors import ExecutionError
from ..shield.validation import _float, _object, _structure

MAX_REQUEST = 256 * 1024


def dispatch(app, request):
    if type(request) is not dict or set(request) - {"method", "params"}:
        raise ValueError
    params = request.get("params", {})
    if type(params) is not dict:
        raise ValueError
    # Keep filesystem paths, Store migration and arbitrary attributes out of requests.
    routes = {
        "catalog": app.catalog,
        "data.import_csv": app.data.import_csv,
        "data.rows": app.data.rows,
        "data.status": app.data.status,
        "data.issues": app.data.issues,
        "state.get": app.state.get,
        "state.put": app.state.put,
        "events.publish": app.events.publish,
        "events.pending": app.events.pending,
        "events.latest": app.events.latest,
        "events.ack": app.events.ack,
        "ask": app.ask,
    }
    method = request.get("method")
    if method == "jobs.transform":
        target = app.jobs.transform
    elif isinstance(method, str) and method in routes:
        target = routes[method]
    else:
        raise ValueError
    inspect.signature(target).bind(**params)
    return target(**params)


def handle(folder, raw):
    try:
        if len(raw) > MAX_REQUEST:
            raise ValueError
        _structure(raw)
        request = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_object,
                             parse_constant=_float, parse_float=_float)
        return {"version": 1, "result": dispatch(SALT(folder), request)}
    except ConflictError:
        code = "conflict"
    except (ValueError, TypeError, RecursionError):
        code = "invalid_request"
    except (sqlite3.Error, OSError):
        code = "storage_error"
    except ExecutionError as exc:
        code = exc.code
    return {"version": 1, "error": code}


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", required=True)
    options = parser.parse_args()
    reply = handle(options.folder, sys.stdin.buffer.read(MAX_REQUEST + 1))
    print(json.dumps(reply, ensure_ascii=True, allow_nan=False))
    if "error" in reply:
        raise SystemExit(1)


if __name__ == "__main__":
    cli()
