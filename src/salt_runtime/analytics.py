"""Deterministic in-memory reports for validated dataset selections."""
import csv
from decimal import Context, Decimal, InvalidOperation, ROUND_HALF_EVEN, localcontext
import io
import json
import re

from .errors import InvalidWorkload

REPORTS = ("summary", "count", "trim", "lowercase", "absolute", "round")
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?")


def _number(text, index):
    text = text.strip()
    if len(text) <= 80 and NUMBER.fullmatch(text):
        try:
            value = Decimal(text)
            if value.adjusted() < 30 and value.as_tuple().exponent >= -18:
                return value
        except InvalidOperation:
            pass
    raise InvalidWorkload(f"Selected item {index} needs a decimal with up to 30 integer and 18 fractional digits.")


def _text(value):
    return format(value.normalize(), "f") if value else "0"


def calculate(items, groups, operation):
    if operation not in REPORTS:
        raise InvalidWorkload("Unknown report operation.")
    # A sum needs at most 30 integer digits plus 5 for 100,000 rows and
    # 18 fractional digits. Leave guard digits for division before rounding.
    with localcontext(Context(prec=80, rounding=ROUND_HALF_EVEN)):
        if operation not in ("summary", "count"):
            if groups is not None:
                raise InvalidWorkload("Grouping requires summary or count.")
            rows = []
            for i, item in enumerate(items, 1):
                if operation == "trim":
                    value = item.strip()
                elif operation == "lowercase":
                    value = item.lower()
                else:
                    number = _number(item, i)
                    value = _text(abs(number) if operation == "absolute" else round(number, 2))
                rows.append([value])
            return ["value"], rows

        buckets = {} if groups is not None else {None: [0, Decimal(0), None, None]}
        for i, item in enumerate(items, 1):
            key = groups[i-1] if groups is not None else None
            stats = buckets.setdefault(key, [0, Decimal(0), None, None])
            stats[0] += 1
            if operation == "summary":
                value = _number(item, i)
                stats[1] += value
                if stats[2] is None or value < stats[2]:
                    stats[2] = value
                if stats[3] is None or value > stats[3]:
                    stats[3] = value

        columns = (["group"] if groups is not None else []) + ["count"]
        if operation == "summary":
            columns.extend(["sum", "average", "min", "max"])
        rows = []
        for key, (count, total, low, high) in buckets.items():
            row = ([key] if groups is not None else []) + [count]
            if operation == "summary":
                row.append(_text(total))
                row.extend([_text(round(total/count, 18)), _text(low), _text(high)]
                           if count else [None, None, None])
            rows.append(row)
        return columns, rows


def _spreadsheet(value):
    if isinstance(value, str) and value.lstrip("\ufeff").lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")):
        return "'"+value
    return value


def serialize(columns, rows, operation, kind):
    if kind == "json":
        return json.dumps([dict(zip(columns, row)) for row in rows], ensure_ascii=False)
    if kind != "csv":
        raise InvalidWorkload("Select CSV or JSON for report output.")
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, quoting=csv.QUOTE_ALL)
    writer.writerow(columns)
    for row in rows:
        if columns[0] == "group" or operation in ("trim", "lowercase"):
            row = [_spreadsheet(row[0]), *row[1:]]
        writer.writerow(row)
    return buffer.getvalue()
