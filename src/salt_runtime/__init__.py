"""Public Python interface for local SALT workloads."""
from .core.concurrent import orchestrate
from .core.serial import execute
from .errors import ExecutionError, InvalidWorkload
from .shield.validation import load_job
from .core.operations import OPERATIONS

__all__ = ["execute", "orchestrate", "load_job", "OPERATIONS",
           "ExecutionError", "InvalidWorkload"]
