"""Small, plain-value CSV and single-sheet Excel tables for local inboxes."""
from io import BytesIO, StringIO
import csv
import re
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED, ZIP_STORED
import zlib

from .sources import _cell

LIMIT = 256 * 1024


def records(rows):
    rows = iter(rows)
    header = [str(k).strip() for k in next(rows, [])]
    if (not 1 <= len(header) <= 64 or not all(header) or len(set(header)) != len(header)
            or any(len(k) > 160 or "\0" in k for k in header)):
        raise ValueError("Use a header with 1 to 64 unique column names.")
    result, size = [], 0
    overhead = sum(len(k.encode()) + 6 for k in header)
    for row in rows:
        if not row:
            continue
        if len(row) != len(header):
            raise ValueError("Every row must have the same columns as the header.")
        values = [_cell(v) for v in row]
        size += overhead + sum(len(v.encode()) for v in values)
        if size > LIMIT or len(result) >= 5000:
            raise ValueError("Split the table into smaller files.")
        result.append(dict(zip(header, values)))
    if not result:
        raise ValueError("Include at least one row below the header.")
    return result


def _xml(book, name):
    info = book.getinfo(name)
    if info.compress_type not in (ZIP_DEFLATED, ZIP_STORED) or info.flag_bits & 1:
        raise ValueError("Use a standard unencrypted workbook.")
    raw = book.read(info)
    if b"\0" in raw or b"<!" in raw or raw.count(b"<") > 100000:
        raise ValueError("Unsupported workbook XML.")
    return ET.fromstring(raw.decode("utf-8-sig"))


def _text(node):
    return "".join(t.text or "" for t in node.iterfind(".//{*}t"))


def _sheet(book):
    files = book.infolist()
    if (len(files) > 100 or len(set(book.namelist())) != len(files)
            or sum(f.file_size for f in files) > 2 * 1024**2
            or any(f.filename.lower().endswith(".bin") for f in files)):
        raise ValueError("Use a small workbook without macros or embedded objects.")
    sheets = _xml(book, "xl/workbook.xml").findall("{*}sheets/{*}sheet")
    if len(sheets) != 1 or sheets[0].get("state", "visible") != "visible":
        raise ValueError("Export one visible sheet per workbook.")
    rid = next(v for k, v in sheets[0].items() if k.endswith("}id"))
    rel = next(e for e in _xml(book, "xl/_rels/workbook.xml.rels") if e.get("Id") == rid)
    target = rel.get("Target", "").removeprefix("/xl/")
    if not re.fullmatch(r"worksheets/sheet[0-9]+\.xml", target) or rel.get("TargetMode") == "External":
        raise ValueError("Use a regular worksheet.")
    strings = []
    if "xl/sharedStrings.xml" in book.namelist():
        strings = [_text(s) for s in _xml(book, "xl/sharedStrings.xml").findall("{*}si")]
    sheet = _xml(book, "xl/" + target)
    if sheet.find(".//{*}f") is not None or sheet.find("{*}mergeCells") is not None:
        raise ValueError("Paste values into an unmerged sheet before importing.")
    width = 0
    for row in sheet.iterfind("{*}sheetData/{*}row"):
        values = []
        for cell in row.iterfind("{*}c"):
            match = re.fullmatch(r"([A-Z]{1,2})[1-9][0-9]*", cell.get("r", ""))
            if not match:
                raise ValueError("Missing worksheet cell address.")
            column = 0
            for letter in match[1]:
                column = 26 * column + ord(letter) - 64
            if not len(values) < column <= (width or 64):
                raise ValueError("Check the header and cell order.")
            values.extend([""] * (column - len(values)))
            value, kind = cell.findtext("{*}v", ""), cell.get("t", "n")
            if kind == "s" and value.isdecimal():
                value = strings[int(value)]
            elif kind == "inlineStr":
                value = _text(cell)
            elif kind not in ("n", "str"):
                raise ValueError("Use plain text and numeric cells.")
            values[-1] = value
        if values:
            width = width or len(values)
            yield values + [""] * (width - len(values))


def table(raw, suffix):
    if len(raw) > LIMIT or not raw:
        raise ValueError("Use a nonempty file up to 256 KiB.")
    if suffix == ".csv":
        try:
            text = raw.decode("utf-8-sig")
            if "\0" in text:
                raise ValueError("Use a UTF-8 CSV file.")
            return records(csv.reader(StringIO(text, newline=""), strict=True))
        except csv.Error as exc:
            raise ValueError("Check the CSV quoting and cell lengths.") from exc
    if suffix != ".xlsx":
        raise ValueError("Choose CSV or XLSX.")
    try:
        with ZipFile(BytesIO(raw)) as book:
            return records(_sheet(book))
    except (BadZipFile, ET.ParseError, LookupError, RuntimeError, EOFError,
            OSError, OverflowError, StopIteration, zlib.error) as exc:
        raise ValueError("Could not read this Excel workbook.") from exc
