"""Shared v1 admission checks. Workload data never controls these limits."""
import json
import math
import re
from pathlib import Path

from salt_errors import InvalidWorkload

OPERATIONS = frozenset(("uppercase", "sha256"))
FILE_BYTES = 16 * 1024**2
INPUT_BYTES = 12 * 1024**2
OUTPUT_BYTES = 32 * 1024**2
MAX_ITEMS = 100_000
MAX_WORKERS = 32


def integer(name, value, low=1, high=2**63 - 1):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer in [{low}, {high}]")


def duration(name, value, allow_zero=False, maximum=86400):
    if (type(value) not in (int, float) or not 0 <= value <= maximum
            or not math.isfinite(value) or (not allow_zero and value == 0)):
        raise ValueError(f"invalid {name}")


def worker_limits(lease, poll, idle, delay, heartbeat, batch, attempts):
    duration("lease", lease)
    duration("poll", poll)
    duration("idle", idle)
    duration("delay", delay, True)
    integer("batch", batch, high=MAX_ITEMS)
    integer("attempts", attempts)
    if heartbeat is not None:
        duration("heartbeat", heartbeat)
        if heartbeat >= lease:
            raise ValueError("heartbeat interval must be less than lease")


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidWorkload("duplicate JSON field")
        result[key] = value
    return result


def _float(value):
    number = float(value)
    if not math.isfinite(number):
        raise InvalidWorkload("non-finite JSON number")
    return number


def _structure(raw):
    """Limit container depth and fanout before Python allocates a JSON tree."""
    # Count delimiters outside strings. A backslash consumes the next byte.
    depth = entries = 0
    quoted = False
    for match in re.finditer(rb'\\.|["{},\[\]]', raw):
        token = match[0]
        if token == b'"':
            quoted = not quoted
        elif not quoted:
            if token in (b'{', b'['):
                depth += 1
                entries += 1
            elif token in (b'}', b']'):
                depth -= 1
            elif token == b',':
                entries += 1
            if depth > 64 or entries > 200000:
                raise InvalidWorkload("JSON structure exceeds limits")


def load_job(path):
    path = Path(path)
    if path.stat().st_size > FILE_BYTES:
        raise InvalidWorkload("file exceeds byte limit")
    with path.open("rb") as stream:
        raw = stream.read(FILE_BYTES + 1)
    if len(raw) > FILE_BYTES:
        raise InvalidWorkload("file exceeds byte limit")
    # Counts include quoted characters, so only the slow path can reject.
    containers = raw.count(b"[") + raw.count(b"{")
    if containers > 64 or containers + raw.count(b",") > 200000:
        _structure(raw)
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_object,
                          parse_constant=_float, parse_float=_float)
    except InvalidWorkload:
        raise
    except (ValueError, RecursionError):
        raise InvalidWorkload("invalid UTF-8 JSON or excessive nesting") from None
    if (not isinstance(data, dict) or type(data.get("version")) is not int
            or data["version"] != 1 or not isinstance(data.get("operation"), str)
            or data["operation"] not in OPERATIONS):
        raise InvalidWorkload("unsupported SALT version or operation")
    items = data.get("items")
    if not isinstance(items, list) or len(items) > MAX_ITEMS:
        raise InvalidWorkload("items must be an array of at most 100000 strings")
    total = output = 0
    for item in items:
        if not isinstance(item, str) or len(item) > 100000:
            raise InvalidWorkload("invalid item type or length")
        try:
            total += len(item.encode())
        except UnicodeEncodeError:
            raise InvalidWorkload("invalid Unicode item") from None
        if total > INPUT_BYTES:
            raise InvalidWorkload("aggregate input exceeds byte limit")
        # Unicode uppercasing can expand one code point into several.
        if data["operation"] == "sha256":
            output += 64
        else:
            output += len(item) if item.isascii() else len(item.upper().encode())
        if output > OUTPUT_BYTES:
            raise InvalidWorkload("aggregate output exceeds byte limit")
    return data
