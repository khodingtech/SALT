"""Small, explicit English grammar for questions about accepted local records."""
from decimal import Decimal
import re

from .compute import _scan, _revision
from .storage import _name

METRICS = {"total": "total", "sum": "total", "average": "mean", "mean": "mean",
           "minimum": "minimum", "maximum": "maximum", "lowest": "minimum",
           "highest": "maximum"}
FIELD = r"([a-z0-9_]+)"


def _parse(text):
    text = " ".join(text.casefold().strip().removesuffix("?").split())
    text = re.sub(r"^(?:what (?:is|was|are|were) |show (?:me )?)?(?:the )?", "", text)
    if text in ("how many rows", "count rows", "row count", "how many records"):
        return "count", None, None, None
    match = re.fullmatch(r"which " + FIELD + r" (?:has|had) (?:the )?(highest|lowest) total " + FIELD, text)
    if match:
        group, rank, column = match.groups()
        return "total", column, group, rank
    match = re.fullmatch(r"([a-z]+) (?:of )?" + FIELD + "(?: by " + FIELD + ")?", text)
    if match and match[1] in METRICS:
        return METRICS[match[1]], match[2], match[3], None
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
    metric, field, group, rank = _parse(question)
    with data._db() as db:
        schema = data._columns(db, dataset)
        column, by = _column(schema, field), _column(schema, group)
        revision = _revision(db, dataset)
        unfinished, rejected = db.execute(
            "SELECT sum(processed<total),sum(rejected) FROM imports WHERE dataset=?",
            (dataset,)).fetchone()
        if metric == "count":
            rows = db.execute("SELECT count(*) FROM records WHERE dataset=?", (dataset,)).fetchone()[0]
            values = [dict(group=None, value=rows, count=rows)]
        else:
            if schema[column] == "text":
                raise ValueError("Use a numeric column.")
            report = _scan(db, dataset, [(column, schema[column] == "money")], by)
            rows = report["rows"]
            values = [dict(group=g["group"], value=g[metric], count=g["count"])
                      for g in report["results"][0]["groups"]]
    if rank and values:
        best = (max if rank == "highest" else min)(Decimal(v["value"]) for v in values)
        values = [v for v in values if Decimal(v["value"]) == best]
    if metric == "count":
        message = f"{rows} accepted rows."
    elif not values:
        message = "No accepted rows to calculate from."
    elif by is None:
        message = f"{metric.capitalize()} {column} is {values[0]['value']}."
    else:
        label = f"{rank} total" if rank else metric
        pairs = ", ".join(f"{v['group']} ({v['value']})" for v in values)
        message = f"{label.capitalize()} {column} by {by} - {pairs}."
    if unfinished or rejected:
        message += (f" Accepted rows only. Unfinished imports {unfinished or 0}, "
                    f"rejected input rows {rejected or 0}.")
    return dict(answer=message, dataset=dataset, revision=revision, rows=rows, metric=metric,
                column=column, group_by=by, rank=rank, values=values,
                unfinished_imports=unfinished or 0, rejected_inputs=rejected or 0)
