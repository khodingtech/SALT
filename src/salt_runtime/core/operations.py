"""Trusted v1 operations. Only reviewed code can extend this registry."""
from collections import namedtuple
import hashlib
import json
from types import MappingProxyType

from ..errors import InvalidWorkload


Operation = namedtuple("Operation", ("apply", "output_bytes"))


def _uppercase_size(item):
    return len(item) if item.isascii() else len(item.upper().encode())


def _sha256(item):
    return hashlib.sha256(item.encode()).hexdigest()


REGISTRY = MappingProxyType({
    "uppercase": Operation(str.upper, _uppercase_size),
    "sha256": Operation(_sha256, lambda item: 64),
})
OPERATIONS = frozenset(REGISTRY)


def resolve(name):
    if not isinstance(name, str) or name not in REGISTRY:
        raise InvalidWorkload("unsupported SALT operation")
    return REGISTRY[name]


def identity(job):
    """Preserve v1 JSON serialization, including metadata and escaped Unicode."""
    return hashlib.sha256(json.dumps(job, sort_keys=True).encode()).hexdigest()
