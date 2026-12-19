"""Project a bounded UTF-8 dataset into an ordinary version 1 workload."""
import argparse
import csv
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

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


def project(raw, kind, column=None, operation="uppercase", where=None, equals=None):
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
        job = validate_job(dict(version=1, operation=operation, items=items))
        source = json.dumps(job, ensure_ascii=False, separators=(",", ":"))
        if len(source.encode()) > FILE_BYTES:
            raise InvalidWorkload("Generated workload exceeds 16 MiB.")
        return dict(fields=fields, rows=count, selected=len(items), source=source)
    except InvalidWorkload:
        raise
    except (ValueError, csv.Error, RecursionError):
        raise InvalidWorkload("Invalid UTF-8, CSV or JSON data.") from None


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--column", required=True)
    parser.add_argument("--operation", choices=sorted(OPERATIONS), required=True)
    parser.add_argument("--where")
    parser.add_argument("--equals")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.out.suffix != ".slt":
        parser.error("Choose a new .slt output file.")
    try:
        with args.dataset.open("rb") as stream:
            result = project(stream.read(FILE_BYTES+1), args.dataset.suffix.lower()[1:],
                             args.column, args.operation, args.where, args.equals)
        with TemporaryDirectory(dir=args.out.parent) as folder:
            draft = Path(folder) / "workload"
            draft.write_bytes(result.pop("source").encode())
            os.link(draft, args.out)
        print(json.dumps(result))
    except (InvalidWorkload, OSError) as exc:
        parser.error(str(exc))
