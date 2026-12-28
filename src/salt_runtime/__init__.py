"""Public Python interface for local SALT workloads."""
from .core.concurrent import orchestrate
from .core.serial import execute
from .errors import ExecutionError, InvalidWorkload
from .shield.validation import load_job
from .core.operations import OPERATIONS

__version__ = "2.0.0"

__all__ = ["execute", "orchestrate", "load_job", "OPERATIONS",
           "ExecutionError", "InvalidWorkload"]

# Load optional integration APIs only for applications requesting them.
__all__.extend(["SALT", "ConflictError", "Connect"])


def __getattr__(name):
    if name in ("SALT", "ConflictError", "Connect"):
        from . import services
        return getattr(services, name)
    raise AttributeError(name)
