"""Start a product, run an offline demo or inspect a SALT project."""
import argparse
import json
from pathlib import Path
import sqlite3
import tempfile
import time

from . import Connect, SALT
from .report import html_report

PRODUCTS = {
    "shop": {"folder": "var/shop", "methods": [
        "monitor.snapshot", "events.publish_many", "events.pending", "events.ack",
        "compute.summarize", "cache.stats",
        "data.import_csv", "data.analyze", "data.top", "data.rows", "data.issues"]},
    "desk": {"folder": "var/desk", "methods": [
        "monitor.snapshot", "events.publish_many", "events.pending", "events.ack",
        "compute.embed_many", "rag.index", "rag.search", "rag.answer", "rag.embed", "rag.vectors"]},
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
        "README.md": ("# SALT starter\n\nUse Python with the SALT services.12 wheel installed. "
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


def demo(*, for_report=False):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "demo"
        init(root)
        router = Connect.load(root / "salt.json")
        if for_report:
            router.monitor()
            start = time.monotonic()
        router.call("shop", "data.import_csv", dataset="stock", key="sku",
                    text="sku,item,category,quantity,sold\n001,Paint,Decor,6,3\n"
                         "002,Brush,Decor,2,8\n003,Bolts,Tools,90,10",
                    schema={"sku": "text", "item": "text", "category": "text",
                            "quantity": "uint", "sold": "uint"})
        options = dict(dataset="stock", columns=["quantity", "sold"],
                       group_by="category", use_cache=True)
        first = router.call("shop", "compute.summarize", **options)
        repeat = router.call("shop", "compute.summarize", **options)
        totals = first["results"][0]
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
        if for_report:
            time.sleep(max(0, .3 - (time.monotonic() - start)))
        result = dict(stock=totals["groups"], low_stock=pending["payload"], delivery=sent,
                      compute=dict(first_scan=first["rows_scanned"], repeat_scan=repeat["rows_scanned"],
                                   cache=repeat["cache"], sold=first["results"][1]["groups"]),
                      guidance=reply, products=router.monitor(verify=True))
        if for_report:
            result["permissions"] = router.permissions()
        return result


def _show_demo(result, output):
    page = html_report(result["products"], permissions=result["permissions"], example=result)
    if output:
        with output.open("x", encoding="utf-8") as stream:
            stream.write(page)
        print("Saved", output)
        return
    import webbrowser
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", prefix="SALT-demo-",
                                     suffix=".html", delete=False) as stream:
        stream.write(page)
    path = Path(stream.name)
    print("Demo report saved to", path)
    if not webbrowser.open(path.as_uri()):
        raise OSError("Open the saved HTML file in your browser.")


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="operation", required=True)
    starter = cmds.add_parser("init")
    starter.add_argument("directory", type=Path)
    starter.add_argument("--template", choices=["business", "machine", "documents", "shop"], default="shop")
    cmds.add_parser("showcase", help="Try both workflows with fictional data")
    pipe = cmds.add_parser("pipeline", help="Run or check an ordered service workflow")
    pipe.add_argument("project", type=Path)
    pipe.add_argument("product")
    pipe.add_argument("workflow", type=Path)
    pipe.add_argument("--inputs", type=Path)
    pipe.add_argument("--dry-run", action="store_true")
    consume = cmds.add_parser("consume", help="Process queued JSON objects with a pipeline")
    consume.add_argument("project", type=Path)
    consume.add_argument("product")
    consume.add_argument("topic")
    consume.add_argument("workflow", type=Path)
    consume.add_argument("--limit", type=int, default=1)
    question = cmds.add_parser("question", help="Calculate a question about accepted rows")
    question.add_argument("project", type=Path)
    question.add_argument("product")
    question.add_argument("dataset")
    question.add_argument("question")
    output = cmds.add_parser("demo").add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true")
    output.add_argument("--html", type=Path, help="Save the demo to a new HTML file")
    output.add_argument("--open", action="store_true", help="Open a local demo report")
    relay = cmds.add_parser("relay", allow_abbrev=False, help="Preview a transfer or send with --send")
    relay.add_argument("project", type=Path)
    relay.add_argument("source")
    relay.add_argument("destination")
    relay.add_argument("topic")
    relay.add_argument("--limit", type=int, default=10)
    relay.add_argument("--send", action="store_true", help="Transfer and acknowledge the current batch")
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
            from .structure import create
            if args.template == "shop":
                init(args.directory)
            else:
                create(args.directory, args.template)
            print("Created", args.directory)
        elif args.operation == "pipeline":
            from .structure import execute
            result = execute(args.project, args.product, args.workflow, args.inputs,
                             dry_run=args.dry_run)
            print(json.dumps(result, indent=2))
            if not result["ok"]:
                raise SystemExit(1)
        elif args.operation == "consume":
            from ..shield.validation import load_document
            result = Connect.load(args.project).consume(args.product, args.topic,
                                                       load_document(args.workflow), limit=args.limit)
            print(json.dumps(result, indent=2))
            if not result["ok"]:
                raise SystemExit(1)
        elif args.operation == "question":
            print(json.dumps(Connect.load(args.project).call(
                args.product, "data.answer", dataset=args.dataset, question=args.question), indent=2))
        elif args.operation == "showcase":
            from .structure import showcase
            for name, report in showcase():
                print(name.title(), "|", " > ".join(s["id"] for s in report["steps"]))
                result = report["output"]
                if name == "business":
                    print(result["answer"], "Accepted rows:", result["rows"])
                else:
                    print("Pending maintenance alerts:", result["pending"])
        elif args.operation == "relay":
            router = Connect.load(args.project)
            action = router.relay if args.send else router.preview_relay
            result = action(args.source, args.destination, args.topic, limit=args.limit)
            print(json.dumps(dict(preview=not args.send, **result), indent=2))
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
            result = demo(for_report=bool(args.open or args.html))
            if args.open or args.html:
                _show_demo(result, args.html)
            elif args.json:
                print(json.dumps(result))
            else:
                for group in result["stock"]:
                    print(group["group"], "units:", group["total"])
                compute = result["compute"]
                print("Stock and sales | rows scanned:", compute["first_scan"],
                      "| on repeat:", compute["repeat_scan"], "| cache:", compute["cache"])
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
                    stream.write(html_report(report, permissions=router.permissions()))
                print("Saved", args.html)
            else:
                print(json.dumps(report, indent=2))
    except (ValueError, TypeError, OSError, sqlite3.Error, RecursionError) as error:
        parser.error(str(error))
