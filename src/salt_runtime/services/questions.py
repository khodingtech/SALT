"""Small, explicit English grammar for questions about accepted local records."""
from decimal import Decimal
import re

from .compute import _scan, _revision
from .storage import _name

METRICS = {"total": "total", "sum": "total", "average": "mean", "mean": "mean",
           "minimum": "minimum", "maximum": "maximum", "lowest": "minimum",
           "highest": "maximum"}
FIELD = r"([a-z0-9_]+)"


def _parse(text, dataset):
    text = " ".join(text.casefold().strip().removesuffix("?").split())
    text = re.sub(r"^(?:what (?:is|was|are|were) |show (?:me )?)?(?:the )?", "", text)
    # "in <place>" always means a named branch. Never interpret it as a date.
    text = text.replace("how much did we make in sales", "how much did we sell")
    text, separator, location = text.partition(" in ")
    target = location if separator else None
    match = re.fullmatch(r"(?:how many|count) " + FIELD + "(?: (?:by|per) " + FIELD + ")?", text)
    if text == "row count" or (match and match[1] in {"rows", "records", dataset.casefold()}):
        by = match[2] if match else None
        if target and by:
            raise ValueError("Choose a single branch or group all rows.")
        return "count", None, "branch" if target else by, None, target
    if text == "how much did we sell":
        return "total", "sales", "branch" if target else None, None, target
    if target is None:
        match = re.fullmatch(r"which " + FIELD + r" (?:has|had) (?:the )?(highest|lowest|most|least) (?:total )?" + FIELD, text)
        if match:
            group, rank, column = match.groups()
            rank = "highest" if rank in ("highest", "most") else "lowest"
            return "total", column, group, rank, None
        match = re.fullmatch(r"which branch sold (?:the )?(most|least)", text)
        if match:
            rank = "highest" if match[1] == "most" else "lowest"
            return "total", "sales", "branch", rank, None
    match = re.fullmatch(r"([a-z]+) (?:of )?" + FIELD + "(?: (?:by|per) " + FIELD + ")?", text)
    if match and match[1] in METRICS and not (target and match[3]):
        return METRICS[match[1]], match[2], "branch" if target else match[3], None, target
    raise ValueError("Try 'total sales by branch', 'average units' or 'how many rows?'.")


def _column(schema, word):
    if word is None:
        return None
    matches = [name for name in schema if name.casefold() == word]
    if len(matches) != 1:
        raise ValueError("Choose one unambiguous column name.")
    return matches[0]


def answer(data, dataset, question):
    _name(dataset)
    if type(question) is not str or len(question.encode()) > 512:
        raise ValueError("Ask a short question.")
    metric, field, group, rank, target = _parse(question, dataset)
    with data._db() as db:
        schema = data._columns(db, dataset)
        column, by = _column(schema, field), _column(schema, group)
        revision = _revision(db, dataset)
        unfinished, rejected, duplicates = db.execute(
            "SELECT sum(processed<total),sum(rejected),sum(duplicates) FROM imports WHERE dataset=?",
            (dataset,)).fetchone()
        if metric == "count" and by is None:
            rows = db.execute("SELECT count(*) FROM records WHERE dataset=?", (dataset,)).fetchone()[0]
            values = [dict(group=None, value=rows, count=rows)]
        else:
            if column is not None and schema[column] == "text":
                raise ValueError("Use a numeric column.")
            report = _scan(db, dataset, [(column, schema.get(column) == "money")], by)
            rows = report["rows"]
            values = [dict(group=g["group"], value=g[metric], count=g["count"])
                      for g in report["results"][0]["groups"]]
    if target is not None:
        values = [v for v in values if str(v["group"]).casefold() == target]
        if len(values) != 1:
            raise ValueError("Use one exact, unambiguous branch name.")
    if rank and values:
        best = (max if rank == "highest" else min)(Decimal(v["value"]) for v in values)
        values = [v for v in values if Decimal(v["value"]) == best]
    if metric == "count" and by is None:
        message = f"{rows} accepted rows."
    elif not values:
        message = "No accepted rows to calculate from."
    elif by is None:
        message = f"{metric.capitalize()} {column} is {values[0]['value']}."
    else:
        label = f"{rank} total" if rank else metric
        pairs = ", ".join(f"{v['group']} ({v['value']})" for v in values)
        title = "Row count" if metric == "count" else f"{label.capitalize()} {column}"
        message = f"{title} by {by} - {pairs}."
    message += f" Unique keys only. Duplicate rows skipped across imports = {duplicates or 0}."
    if unfinished or rejected:
        message += (f" Accepted rows only. Unfinished imports {unfinished or 0}, "
                    f"rejected input rows {rejected or 0}.")
    return dict(answer=message, dataset=dataset, revision=revision, rows=rows, metric=metric,
                column=column, group_by=by, rank=rank, values=values,
                unfinished_imports=unfinished or 0, rejected_inputs=rejected or 0,
                counting="unique_keys", duplicates=duplicates or 0)
