"""Local SALT SDK CLI. One JSON document per invocation."""
import argparse
import json
import sqlite3
import sys

from . import API_VERSION, Client, ExecutionError, validate
from ..errors import cli_error


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, json.dumps(dict(api_version=API_VERSION, error="invalid_arguments")) + "\n")


def _workers(value):
    return "auto" if value == "auto" else int(value)


def cli():
    parser = Parser(prog="salt-sdk", description=__doc__, allow_abbrev=False)
    parser.add_argument("--version", action="version", version=f"SALT SDK API {API_VERSION}")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (("validate", "check a job or workflow without writes"),
                            ("serial", "run or resume a serial job"),
                            ("run", "run or resume a concurrent job"),
                            ("flow", "run or resume a workflow")):
        cmd = commands.add_parser(name, help=help_text, allow_abbrev=False)
        cmd.add_argument("path")
        if name == "validate":
            cmd.add_argument("--workflow", action="store_true")
            continue
        cmd.add_argument("--db", default="salt.db")
        cmd.add_argument("--batch-size", type=int, default=None if name == "run" else 1)
        if name == "run":
            cmd.add_argument("--workers", type=_workers, default=2, help="1 to 32 or auto")
            cmd.add_argument("--max-workers", type=int, default=4)
            cmd.add_argument("--adaptive", action="store_true")
            cmd.add_argument("--schedule", choices=["fifo", "balanced"], default="fifo")
        if name == "flow":
            cmd.add_argument("--parallel", type=int, default=1)
    options = vars(parser.parse_args())
    command = options.pop("command")
    try:
        if command == "validate":
            report = validate(**options)
        else:
            client = Client(options.pop("db"))
            report = getattr(client, command)(**options)
    except (ValueError, OSError, sqlite3.Error, ExecutionError) as exc:
        print(json.dumps(dict(api_version=API_VERSION, **json.loads(cli_error(exc)))),
              file=sys.stderr)
        raise SystemExit(1) from None
    print(json.dumps(dict(api_version=API_VERSION, command=command, report=report)))
