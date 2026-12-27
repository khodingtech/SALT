"""Small, ordered service workflows for a single registered product."""
import json
import re
from time import perf_counter

from .connect import _bind, _result
from ..shield.validation import _structure

MAX_BYTES = 4 * 1024 * 1024
ID = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,47}")


def _size(value, limit):
    size = 0
    for piece in json.JSONEncoder(allow_nan=False).iterencode(value):
        size += len(piece)
        if size > limit:
            raise ValueError("Workflow size limit exceeded.")
    return size


def _ref(path, known):
    if type(path) is not str or len(path) > 256:
        raise ValueError("Expected a step reference.")
    parts = path.split(".")
    if parts[0] not in known or any(not ID.fullmatch(p) and not re.fullmatch(r"[0-9]{1,5}", p)
                                    for p in parts):
        raise ValueError("Use inputs or a previous step.")
    return parts


def _visit(value, lookup):
    if type(value) is dict:
        if "$ref" in value:
            if len(value) != 1:
                raise ValueError("A reference must stand alone.")
            return lookup(value["$ref"])
        return {k: _visit(v, lookup) for k, v in value.items()}
    if type(value) is list:
        return [_visit(v, lookup) for v in value]
    return value


def _validate(app, allowed, plan):
    if (type(plan) is not dict or set(plan) != {"version", "steps", "output"}
            or type(plan["version"]) is not int or plan["version"] != 1
            or type(plan["steps"]) is not list or not 1 <= len(plan["steps"]) <= 20):
        raise ValueError("Use a version 1 pipeline with 1 to 20 steps and an output.")
    known = {"inputs"}
    for step in plan["steps"]:
        if (type(step) is not dict or set(step) - {"id", "method", "params", "when", "require"}
                or type(step.get("id")) is not str or not ID.fullmatch(step["id"])
                or step["id"] in known):
            raise ValueError("Invalid or duplicate step.")
        for test in ("when", "require"):
            if test in step:
                condition = step[test]
                if type(condition) is not dict or set(condition) != {"ref", "equals"}:
                    raise ValueError("Expected ref and equals.")
                _ref(condition["ref"], known)
        params = step.get("params", {})
        if type(params) is not dict or "$ref" in params:
            raise ValueError("Expected named arguments.")
        _visit(params, lambda path: _ref(path, known))
        _bind(app, {"method": step.get("method"), "params": params}, allowed)
        known.add(step["id"])
    _ref(plan["output"], known)


def run(app, allowed, plan, inputs=None, *, dry_run=False, inspect_steps=False, _invoke=None):
    """Preflight all calls. Each successful step keeps its own commit boundary."""
    plan_only = dry_run and inputs is None
    inputs = {} if inputs is None else inputs
    if type(inputs) is not dict or type(dry_run) is not bool:
        raise ValueError("Expected an input object and a boolean dry_run.")
    for obj in (plan, inputs):
        _size(obj, MAX_BYTES)
        _structure(json.dumps(obj, allow_nan=False).encode())
    _validate(app, set(app.catalog()).intersection(allowed), plan)
    values, trace, remaining = {"inputs": inputs}, [], MAX_BYTES

    def lookup(path):
        parts = path.split(".")
        current = values[parts[0]]
        for part in parts[1:]:
            if type(current) is list and part.isdigit() and int(part) < len(current):
                current = current[int(part)]
            elif type(current) is dict and part in current:
                current = current[part]
            else:
                raise ValueError("Missing field.")
        return current

    def check_input(path):
        if path.startswith("inputs."):
            lookup(path)

    def matches(test):
        value = lookup(test["ref"])
        return type(value) is type(test["equals"]) and value == test["equals"]

    # A typed input predicate must not silently turn malformed data into a
    # skipped alert. Step output predicates still resolve at execution time.
    guarded = set()
    for step in plan["steps"]:
        guard = step.get("require")
        if (guard and guard["ref"].count(".") == 1 and guard["ref"].endswith(".rejected") and
                type(guard["equals"]) is int and guard["equals"] == 0):
            guarded.add(guard["ref"].split(".")[0])
        if plan_only:
            continue
        active = True
        for condition in ("when", "require"):
            test = step.get(condition)
            if not test:
                continue
            if not test["ref"].startswith("inputs."):
                active = False  # The predicate depends on an earlier result.
                continue
            try:
                value = lookup(test["ref"])
            except ValueError:
                value = None
            if type(test["equals"]) is bool and type(value) is not bool:
                return dict(ok=False, error="invalid_boolean", failed_step=step["id"],
                            issue=dict(field=test["ref"]), steps=[])
            if type(value) is not type(test["equals"]) or value != test["equals"]:
                active = False
                break
        if active and not dry_run:
            try:
                _visit(step.get("params", {}), check_input)
            except ValueError:
                return dict(ok=False, error="invalid_input", failed_step=step["id"], steps=[])

    if dry_run:
        return dict(ok=True, dry_run=True, steps=[s["id"] for s in plan["steps"]])

    def fail(code):
        trace[-1]["status"] = "failed"
        return dict(ok=False, failed_step=trace[-1]["id"], error=code, steps=trace)

    for step in plan["steps"]:
        name = step["id"]
        trace.append(dict(id=name, method=step["method"], status="pending"))
        try:
            if "when" in step and not matches(step["when"]):
                values[name] = None
                trace[-1]["status"] = "skipped"
                continue
            if "require" in step and not matches(step["require"]):
                return fail("condition_failed")
            params = _visit(step.get("params", {}), lookup)
            # Saved pre-upgrade plans already declare a zero-rejection guard.
            if name in guarded and step["method"] in ("data.import_csv", "data.import_records"):
                params.setdefault("atomic", True)
            _size(params, MAX_BYTES)
        except (ValueError, TypeError, RecursionError):
            return fail("invalid_input")
        target, args = _bind(app, dict(method=step["method"], params=params), allowed)
        if inspect_steps:
            start = perf_counter()
        reply = _result(lambda: target(**args) if _invoke is None
                        else _invoke(name, step["method"], target, args))
        if inspect_steps:
            trace[-1]["elapsed_ms"] = round(1000 * (perf_counter() - start), 2)
        if "error" in reply:
            result = fail(reply["error"])
            if "issue" in reply:
                result["issue"] = reply["issue"]
            return result
        try:
            remaining -= _size(reply["result"], remaining)
        except ValueError:
            return fail("response_limit")
        if inspect_steps:
            rendered = json.dumps(reply["result"], ensure_ascii=False, indent=2)
            trace[-1]["preview"] = rendered[:4096]
            trace[-1]["truncated"] = len(rendered) > 4096
        values[name] = reply["result"]
        trace[-1]["status"] = "done"
    try:
        output = lookup(plan["output"])
    except ValueError:
        return dict(ok=False, failed_step="output", error="missing_output", steps=trace)
    return dict(ok=True, steps=trace, output=output)
