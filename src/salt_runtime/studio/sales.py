"""Bounded requests containing CSV bytes, never local paths."""
from base64 import b64decode
from binascii import Error

from ..services.sales import analyze_csv, inspect_csv


def request(body):
    if type(body) is not dict or type(body.get("csv")) is not str:
        raise ValueError("Choose a CSV file.")
    try:
        raw = b64decode(body["csv"], validate=True)
    except (Error, ValueError):
        raise ValueError("Read the file again.") from None
    if set(body) == {"csv", "style"}:
        return inspect_csv(raw, body["style"])
    if set(body) == {"csv", "style", "columns", "question"}:
        return analyze_csv(raw, body["columns"], body["question"], body["style"])
    raise ValueError("Check your column choices.")
