"""Public failures carry stable categories without task data."""
import json


class InvalidWorkload(ValueError):
    code = "invalid_workload"


class ExecutionError(RuntimeError):
    def __init__(self, code, message, **counts):
        self.code = code
        self.counts = counts
        super().__init__(message)


def cli_error(error):
    if isinstance(error, (ExecutionError, InvalidWorkload)):
        return json.dumps(dict(error=error.code, message=str(error),
                               **getattr(error, "counts", {})))
    if isinstance(error, ValueError):
        return json.dumps(dict(error="invalid_configuration"))
    return json.dumps(dict(error="storage_error"))
