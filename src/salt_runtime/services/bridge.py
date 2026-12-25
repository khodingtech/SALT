"""One UTF-8 JSON request on stdin, one reply on stdout. No network listener."""
import argparse
import json
import sys

from . import SALT, Connect
from .connect import batch, dispatch, _result
from ..shield.validation import _float, _object, _structure

MAX_REQUEST = 256 * 1024


def handle(folder, raw, *, project=None, product=None):
    def run():
        if len(raw) > MAX_REQUEST:
            raise ValueError
        _structure(raw)
        req = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_object,
                         parse_constant=_float, parse_float=_float)
        is_batch = type(req) is dict and set(req) == {"batch"}
        if type(req) is dict and "pipeline" in req:
            if set(req) - {"pipeline", "inputs", "dry_run"}:
                raise ValueError("Unknown workflow field.")
            params = dict(plan=req["pipeline"], inputs=req.get("inputs", {}),
                          dry_run=req.get("dry_run", False))
            if project is not None:
                return Connect.load(project).pipeline(product, **params)
            return SALT(folder).pipeline(**params)
        if project is not None:
            router = Connect.load(project)
            if is_batch:
                return router.batch(product, req["batch"])
            app, allowed = router._lookup(product)
            return dispatch(app, req, allowed)
        app = SALT(folder)
        return batch(app, req["batch"]) if is_batch else dispatch(app, req)

    return {"version": 1, **_result(run)}


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--folder")
    source.add_argument("--project")
    parser.add_argument("--product")
    options = parser.parse_args()
    if bool(options.project) != bool(options.product):
        parser.error("Use --project and --product together.")
    reply = handle(options.folder, sys.stdin.buffer.read(MAX_REQUEST + 1),
                   project=options.project, product=options.product)
    print(json.dumps(reply, ensure_ascii=True, allow_nan=False))
    if "error" in reply:
        raise SystemExit(1)


if __name__ == "__main__":
    cli()
