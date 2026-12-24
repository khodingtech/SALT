"""Start a product, run an offline demo or inspect a SALT project."""
import argparse
from html import escape
import json
from pathlib import Path
import sqlite3
import tempfile
import time

from . import Connect, SALT

PRODUCTS = {
    "shop": {"folder": "var/shop", "methods": [
        "monitor.snapshot", "events.publish_many", "events.pending", "events.ack",
        "data.import_csv", "data.analyze", "data.top", "data.rows", "data.issues"]},
    "desk": {"folder": "var/desk", "methods": [
        "monitor.snapshot", "events.publish_many", "events.pending", "events.ack",
        "rag.index", "rag.search", "rag.answer", "rag.embed", "rag.vectors"]},
}

MAIN = '''"""Run from this folder with the SALT wheel installed."""
from pathlib import Path
from salt_runtime import Connect
from services.stock import ingest

root = Path(__file__).resolve().parent
router = Connect.load(root / "salt.json")
if __name__ == "__main__":
    print(ingest(router, (root / "inputs" / "stock.csv").read_text(encoding="utf-8")))
    print(router.monitor())
'''

STOCK_SERVICE = '''"""Keep application decisions separate from file and transport code."""
def ingest(router, text):
    router.call("shop", "data.import_csv", dataset="products", text=text, key="sku",
                schema={"sku": "text", "item": "text", "quantity": "uint"})
    return router.call("shop", "data.analyze", dataset="products", column="quantity")
'''

SMOKE = '''import tempfile
import unittest
from salt_runtime import Connect
from services.stock import ingest


class StockTest(unittest.TestCase):
    def test_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            router = Connect().register("shop", tmp)
            result = ingest(router, "sku,item,quantity\\n001,Brush,6")
            self.assertEqual(result["groups"][0]["total"], "6")
'''


def init(root):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=False)
    files = {
        "salt.json": json.dumps({"version": 1, "products": PRODUCTS}, indent=2) + "\n",
        "main.py": MAIN, "services/__init__.py": "", "services/stock.py": STOCK_SERVICE,
        "tests/test_stock.py": SMOKE, "inputs/stock.csv": "sku,item,quantity\n001,Paint,6\n002,Brush,4\n",
        "adapters/README.md": "# Adapters\n\nKeep device, file and API integrations here.\n",
        "docs/README.md": "# Product notes\n\nDocument the product contract and failure handling here.\n",
        ".gitignore": "var/\n__pycache__/\n*.pyc\n.env\n.venv/\n",
        "README.md": ("# SALT starter\n\nUse Python with the SALT services.3 wheel installed. "
                      "Run python main.py and python -m unittest discover -s tests. "
                      "Keep local databases under var/ and service permissions in salt.json. "
                      "Run salt-kit monitor salt.json to inspect both products.\n"),
    }
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
    (root / "var").mkdir()


def demo():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "demo"
        init(root)
        router = Connect.load(root / "salt.json")
        router.call("shop", "data.import_csv", dataset="stock", key="sku",
                    text="sku,item,category,quantity\n001,Paint,Decor,6\n002,Brush,Decor,2\n003,Bolts,Tools,90",
                    schema={"sku": "text", "item": "text", "category": "text", "quantity": "uint"})
        totals = router.call("shop", "data.analyze", dataset="stock", column="quantity",
                             group_by="category")
        item = router.call("shop", "data.top", dataset="stock", column="quantity",
                           limit=1, descending=False)[0]["values"]
        router.call("shop", "events.publish_many", events=[
            {"event_id": "sample-1", "topic": "low-stock", "payload": item}])
        sent = router.relay("shop", "desk", "low-stock")
        router.call("desk", "rag.index", source="shop-handbook", text=(
            "Low stock procedure: ask the store manager to approve a reorder.\n\n"
            "Damaged goods should be set aside for inspection."))
        pending = router.call("desk", "events.pending")[0]
        reply = router.call("desk", "rag.answer", question="What is the low stock procedure?")
        if reply["answer"]:
            router.call("desk", "events.ack", event_id=pending["event_id"])
        return dict(stock=totals["groups"], low_stock=pending["payload"], delivery=sent,
                    guidance=reply, products=router.monitor(verify=True))


def _cards(report):
    for product, snap in report.items():
        host = snap["host"]
        def percent(value):
            return "n/a" if value is None else f"{value}%"
        disk = host["free_bytes"]
        free = "n/a" if disk is None else f"{disk / 1024**3:.1f} GiB"
        rows = []
        for name, stats in snap["databases"].items():
            details = " · ".join(f"{k} {v}" for k, v in stats.items() if k not in ("bytes", "status"))
            rows.append(f"<tr><th>{name}</th><td>{stats['status']}</td><td>{escape(details)}</td>"
                        f"<td>{stats.get('bytes', 0):,}</td></tr>")
        alerts = " · ".join(snap["alerts"]).replace("_", " ") or "No warnings"
        yield f"""<section><header><h2>{escape(product)}</h2><b class="{snap['status']}">{snap['status']}</b></header>
        <p>{escape(alerts)}</p><div class="scroll"><table><thead><tr><th>Service</th>
        <th>Status</th><th>Activity</th><th>Bytes</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
        <footer>Host CPU {percent(host['cpu'])} · RAM {percent(host['ram'])} · Disk free {free}
        · {escape(snap['checked_utc'])}</footer></section>"""


def html_report(report):
    return """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>SALT Monitor</title>
<style>*{box-sizing:border-box}body{font:16px/1.45 system-ui,sans-serif;background:#f3f7fa;
color:#122b3a;margin:0}main{max-width:1020px;margin:auto;padding:32px 5%}
h1,h2,p{margin:0 0 10px}header{display:flex;justify-content:space-between;align-items:center}
section{border:1px solid #d8e4e9;background:white;padding:24px;border-radius:14px;margin-top:20px}
.scroll{overflow:auto}table{width:100%;border-collapse:collapse;text-align:left;font-size:15px}
th,td{padding:11px 9px;border-bottom:1px solid #dee7ec}footer,p{color:#486071}
footer{margin-top:18px;font-size:14px}b{padding:4px 12px;border-radius:18px;background:#e6edf2}
.ok{background:#d9f7ee;color:#036853}.attention{background:#fff0cd;color:#974800}
thead{background:#eff5f8}h1{letter-spacing:-1px}h2{overflow-wrap:anywhere}</style></head>
<body><main><h1>SALT Monitor</h1><p>Local product snapshot · Run Monitor again to refresh.</p>""" + (
        "".join(_cards(report)) or "<p>No products have enabled monitoring.</p>") + "</main></body></html>"


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="operation", required=True)
    cmds.add_parser("init").add_argument("directory", type=Path)
    cmds.add_parser("demo").add_argument("--json", action="store_true")
    cmds.add_parser("catalog")
    export = cmds.add_parser("export", help="Write passages and embeddings to a new JSONL file")
    export.add_argument("project", type=Path)
    export.add_argument("product")
    export.add_argument("output", type=Path)
    export.add_argument("--collection", default="default")
    monitor = cmds.add_parser("monitor")
    monitor.add_argument("project", type=Path)
    monitor.add_argument("--verify", action="store_true")
    monitor.add_argument("--html", type=Path)
    args = parser.parse_args()
    try:
        if args.operation == "init":
            init(args.directory)
            print("Created", args.directory)
        elif args.operation == "export":
            router = Connect.load(args.project)
            cursor = count = 0
            with args.output.open("x", encoding="utf-8", newline="\n") as stream:
                while True:
                    page = router.call(args.product, "rag.vectors",
                                       collection=args.collection, after=cursor)
                    if not page:
                        break
                    for row in page:
                        stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                        cursor = row["sequence"]
                        count += 1
            print("Exported", count, "passages to", args.output)
        elif args.operation == "catalog":
            print(json.dumps(SALT.catalog(), indent=2))
        elif args.operation == "demo":
            result = demo()
            if args.json:
                print(json.dumps(result))
            else:
                for group in result["stock"]:
                    print(group["group"], "units:", group["total"])
                item = result["low_stock"]
                print(f"Low stock: {item['item']} ({item['quantity']} left)")
                print("Shop to desk: delivered", result["delivery"]["delivered"], "alert")
                print(result["guidance"]["answer"])
                print("Source:", result["guidance"]["citations"][0]["source"])
                for name, snap in result["products"].items():
                    print(name, snap["status"], "| pending:", snap["databases"]["app"]["pending"])
        else:
            router = Connect.load(args.project)
            router.monitor()
            time.sleep(.3)
            report = router.monitor(verify=args.verify)
            if args.html:
                with args.html.open("x", encoding="utf-8") as stream:
                    stream.write(html_report(report))
                print("Saved", args.html)
            else:
                print(json.dumps(report, indent=2))
    except (ValueError, OSError, sqlite3.Error, RecursionError) as error:
        parser.error(str(error))
