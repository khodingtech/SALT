"""Create a v1 workload or a CSV or JSON analytics report."""
import argparse
import csv
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from .analytics import REPORTS, calculate, serialize
from .errors import InvalidWorkload
from .shield.validation import FILE_BYTES, MAX_ITEMS, OPERATIONS, validate_job, _object, _structure


def _reject_number(_):
    raise InvalidWorkload("Non-finite JSON numbers are unsupported.")


def _records(text, kind):
    if kind == "csv":
        if text.count(",") > 1_000_000:
            raise InvalidWorkload("CSV exceeds one million commas.")
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        fields = next(reader, [])
        return fields, reader
    if kind != "json":
        raise InvalidWorkload("Choose a CSV or JSON file.")
    _structure(text.encode())
    # Preserve exact numeric spelling, including long identifiers and trailing zeros.
    rows = json.loads(text, object_pairs_hook=_object, parse_int=str, parse_float=str,
                      parse_constant=_reject_number)
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
        raise InvalidWorkload("Expected a nonempty array of JSON objects.")
    fields = list(rows[0])

    def values():
        for row in rows:
            if not isinstance(row, dict) or row.keys() != rows[0].keys():
                raise InvalidWorkload("Every JSON record must have the same fields.")
            yield [row[key] for key in fields]

    return fields, values()


def _select(raw, kind, column, where, equals, group_by):
    """Validate the entire input before returning a projection, even for filtered rows."""
    if len(raw) > FILE_BYTES:
        raise InvalidWorkload("Dataset exceeds 16 MiB.")
    try:
        fields, rows = _records(raw.decode("utf-8-sig"), kind)
        if (not 1 <= len(fields) <= 256 or len(set(fields)) != len(fields)
                or any(not key.strip() or len(key) > 128 for key in fields)):
            raise InvalidWorkload("Use 1–256 unique nonblank field names of up to 128 characters.")
        if column is None:
            column = fields[0]
        if column not in fields or (where is not None and where not in fields):
            raise InvalidWorkload("Unknown column.")
        if (where is None) != (equals is None) or (equals is not None and not isinstance(equals, str)):
            raise InvalidWorkload("Provide both filter column and exact value.")
        index = fields.index(column)
        match = fields.index(where) if where is not None else None
        if group_by is not None and group_by not in fields:
            raise InvalidWorkload("Unknown group column.")
        group = fields.index(group_by) if group_by is not None else None
        groups = [] if group is not None else None
        items = []
        count = 0
        for key in fields:
            key.encode()
        for count, row in enumerate(rows, 1):
            if count > MAX_ITEMS:
                raise InvalidWorkload("Dataset exceeds 100000 records.")
            if len(row) != len(fields):
                raise InvalidWorkload(f"Wrong field count in record {count}.")
            for value in row:
                if not isinstance(value, str):
                    raise InvalidWorkload(f"Expected text or numbers in record {count}.")
                value.encode()
            if match is None or row[match] == equals:
                items.append(row[index])
                if groups is not None:
                    groups.append(row[group])
        return fields, count, items, groups
    except InvalidWorkload:
        raise
    except (ValueError, csv.Error, RecursionError):
        raise InvalidWorkload("Invalid UTF-8, CSV or JSON data.") from None


def project(raw, kind, column=None, operation="uppercase", where=None, equals=None,
            *, group_by=None, output=None):
    fields, count, items, groups = _select(raw, kind, column, where, equals, group_by)
    result = dict(fields=fields, rows=count, selected=len(items))
    if operation in REPORTS:
        columns, rows = calculate(items, groups, operation)
        if output is None:
            return dict(result, columns=columns, records=rows)
        source = serialize(columns, rows, operation, output)
    else:
        if group_by is not None or output not in (None, "slt"):
            raise InvalidWorkload("Workload operations require .slt output without grouping.")
        job = validate_job(dict(version=1, operation=operation, items=items))
        source = json.dumps(job, ensure_ascii=False, separators=(",", ":"))
    if len(source.encode()) > FILE_BYTES:
        raise InvalidWorkload("Generated file exceeds 16 MiB.")
    return dict(result, source=source)


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--column", required=True)
    parser.add_argument("--operation", choices=sorted(OPERATIONS)+list(REPORTS), required=True)
    parser.add_argument("--group-by")
    parser.add_argument("--where")
    parser.add_argument("--equals")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    try:
        with args.dataset.open("rb") as stream:
            result = project(stream.read(FILE_BYTES+1), args.dataset.suffix.lower()[1:],
                             args.column, args.operation, args.where, args.equals,
                             group_by=args.group_by, output=args.out.suffix.lower()[1:])
        with TemporaryDirectory(dir=args.out.parent) as folder:
            draft = Path(folder) / "workload"
            draft.write_bytes(result.pop("source").encode())
            os.link(draft, args.out)
        print(json.dumps(result))
    except (InvalidWorkload, OSError) as exc:
        parser.error(str(exc))
