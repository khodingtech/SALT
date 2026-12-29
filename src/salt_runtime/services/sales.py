"""One-file sales checks for trusted Python apps and the local Studio."""
import csv
from io import StringIO
from tempfile import TemporaryDirectory

from . import SALT
from .tabular import LIMIT, records
from .questions import _parse

SCHEMA = {"id": "text", "branch": "text", "sales": "money"}
FORMATS = {"standard": ",", "decimal-comma": ";"}


def _rows(raw, style):
    if type(raw) is not bytes or not 0 < len(raw) <= LIMIT:
        raise ValueError("Choose a nonempty CSV up to 256 KiB.")
    if type(style) is not str or style not in FORMATS:
        raise ValueError("Choose a CSV format.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("Save the CSV as UTF-8.") from None
    if "\0" in text:
        raise ValueError("Use UTF-8 CSV without binary data.")
    try:
        rows = records(csv.reader(StringIO(text, newline=""), delimiter=FORMATS[style], strict=True))
    except csv.Error:
        raise ValueError("Check the CSV quotes and cell lengths.") from None
    if len(rows[0]) < 3:
        raise ValueError("Check the separator. Include an order ID, branch and sales amount.")
    return rows


def inspect_csv(raw, style="standard"):
    rows = _rows(raw, style)
    return {"columns": list(rows[0]), "count": len(rows)}


def analyze_csv(raw, columns, question="Which branch sold the most?", style="standard"):
    """Analyze only mapped fields, withholding answers on rejected records."""
    rows = _rows(raw, style)
    if (type(columns) is not dict or columns.keys() != SCHEMA.keys()
            or not all(type(v) is str and v in rows[0] for v in columns.values())
            or len(set(columns.values())) != 3):
        raise ValueError("Choose three different columns from this file.")
    if type(question) is not str or not question.strip() or len(question.encode()) > 512:
        raise ValueError("Ask a short sales question.")
    selected = []
    for index, row in enumerate(rows, 1):
        item = {k: row[v].strip() for k, v in columns.items()}
        if style == "decimal-comma":
            # Never interpret a thousands separator as a decimal separator.
            if "." in item["sales"]:
                raise ValueError(f"Record {index} needs a decimal comma and no thousands separator.")
            item["sales"] = item["sales"].replace(",", ".")
        if len(item["branch"].encode()) > 256:
            raise ValueError(f"Shorten the branch name in record {index} to 256 bytes or less.")
        selected.append(item)

    with TemporaryDirectory(prefix="salt-sales-") as tmp:
        data = SALT(tmp).data
        run = data.import_records("orders", selected, schema=SCHEMA, key="id", batch_size=1000)
        result = {k: run[k] for k in ("total", "inserted", "duplicates", "rejected")}
        if run["rejected"]:
            result["issues"] = data.issues(run["import_id"], limit=50)
            return result
        # Restrict grouping before running the question so IDs never become output.
        try:
            metric, field, group, _, target = _parse(question, "orders")
        except ValueError:
            raise ValueError("Try 'total sales by branch' or 'how many orders?'.") from None
        if (field not in (None, "sales") or group not in (None, "branch")
                or target == "" or question.strip().rstrip("?").strip().casefold().endswith(" in")):
            raise ValueError("Ask about sales or order counts, grouped by branch.")
        details = data.answer("orders", question)
        if not details["values"]:
            raise ValueError("Check the branch name.")
        result.update(question=question.strip(), metric=metric, values=details["values"],
                      sales=data.answer("orders", "total sales")["values"][0]["value"],
                      branches=data.answer("orders", "total sales by branch")["values"])
        return result


def _bytes(text):
    if type(text) is not str or len(text) > LIMIT:
        raise ValueError("Supply UTF-8 CSV text up to 256 KiB.")
    return text.encode("utf-8")


class Sales:
    """Stateless text interface shared by Python, Connect and the JSON bridge."""

    @staticmethod
    def inspect(text, *, style="standard"):
        return inspect_csv(_bytes(text), style)

    @staticmethod
    def analyze(text, *, columns=None, question="Which branch sold the most?", style="standard"):
        if columns is None:
            columns = {key: key for key in SCHEMA}
        return analyze_csv(_bytes(text), columns, question, style)
