"""Try a temporary shop demo or import a local CSV into SALT Data."""
import argparse
import json
from pathlib import Path
import sqlite3
import tempfile

from . import SALT
from .data import MAX_FILE
from ..shield.validation import _object

STOCK = """sku,item,quantity,price
001,Paint,10,220
002,Bolts,50,1.50
003,Brush,-2,24.99
002,Bolts,50,1.5
004,"Tape, blue",8,35
001,Paint,12,220
005,Gloves,4,49.95
"""
FIELDS = {"sku": "text", "item": "text", "quantity": "uint", "price": "money"}


def demo():
    with tempfile.TemporaryDirectory() as folder:
        params = dict(dataset="stock", text=STOCK, key="sku", schema=FIELDS, batch_size=2)
        print("SALT Data | Shop stock demo | Temporary local database")
        first = SALT(folder).data.import_csv(**params, max_batches=1)
        print(f"Paused after saving {first['processed']} of {first['total']} records.")
        data = SALT(folder).data
        done = data.import_csv(**params)
        print(f"Resumed and checked the remaining {done['newly_processed']} records.")
        print(f"Saved {done['inserted']} products, skipped {done['duplicates']} duplicate, "
              f"flagged {done['rejected']} records.")
        for issue in data.issues(done["import_id"]):
            print(f"  Record {issue['record']} ({issue['field']}): {issue['code']}")
        for row in data.rows("stock"):
            value = row["values"]
            print(f"  {value['sku']}  {value['item']:<14} {value['quantity']:>3} x R{value['price']}")
        repeat = data.import_csv(**params)
        print(f"Repeat run processed {repeat['newly_processed']} new records.")


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="Demonstrate a pause and resume with fictional shop data")
    for name in ("import", "rows", "issues", "status"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--folder", required=True, help="Private SALT application folder")
        if name in ("import", "rows"):
            cmd.add_argument("--dataset", required=True)
        else:
            cmd.add_argument("--import-id", required=True)
        if name == "import":
            cmd.add_argument("file", type=Path)
            cmd.add_argument("--key", required=True)
            cmd.add_argument("--schema", required=True, type=Path, help="JSON column type map")
            cmd.add_argument("--batch-size", type=int, default=100)
            cmd.add_argument("--max-batches", type=int)
        if name in ("rows", "issues"):
            cmd.add_argument("--after", type=int, default=0)
            cmd.add_argument("--limit", type=int, default=25)
    args = vars(parser.parse_args())
    command = args.pop("command")
    if command == "demo":
        return demo()
    data = SALT(args.pop("folder")).data
    try:
        if command == "import":
            with args.pop("file").open("rb") as stream:
                raw = stream.read(MAX_FILE + 1)
            with args.pop("schema").open("rb") as stream:
                spec = stream.read(65537)
            if len(raw) > MAX_FILE or len(spec) > 65536:
                raise ValueError("CSV or schema is too large.")
            schema = json.loads(spec.decode("utf-8-sig"), object_pairs_hook=_object)
            result = data.import_csv(text=raw.decode("utf-8"), schema=schema, **args)
        else:
            result = getattr(data, command)(**args)
    except (ValueError, OSError, sqlite3.Error, RecursionError) as exc:
        parser.error(str(exc))
    print(json.dumps(result))


if __name__ == "__main__":
    cli()
