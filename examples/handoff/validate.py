"""Run two applications in child processes against a fresh temporary workspace."""
import argparse
import csv
from decimal import Decimal
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import webbrowser

from common import Connect, HERE, setup


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def call(command, data=None, expected=0):
    p = subprocess.run(command, input=json.dumps(data), capture_output=True,
                       encoding="utf-8", timeout=60, cwd=HERE)
    require(p.returncode == expected, f"Expected exit {expected}, got {p.returncode}. {p.stderr[-500:]}")
    if expected == 0:
        return json.loads(p.stdout)


def ledger(client, product):
    rows = client.call(product, "data.rows", dataset="orders", limit=50)
    return sorted([r["values"] for r in rows], key=lambda r: r["id"])


def sample():
    days = {str(i): [] for i in range(1, 6)}
    seen = set()
    with (HERE / "orders.csv").open(encoding="utf-8", newline="") as stream:
        for item in csv.DictReader(stream):
            day = item.pop("day")
            require(item["id"] not in seen, "Repeated order ID in the fixture.")
            seen.add(item["id"])
            days[day].append(item)
    require(all(days.values()) and len(seen) <= 50, "Use five nonempty days and at most 50 orders.")
    return days


def run(mode="python"):
    require(mode in ("python", "node"), "Choose python or node.")
    start = perf_counter()
    days = sample()
    with TemporaryDirectory(prefix="SALT handoff ") as folder:
        project = setup(Path(folder))
        client = Connect.load(project)
        python = [sys.executable, "-B"]
        shop = python + ["shop.py", project]
        accounts = python + ["accounts.py", project]
        if mode == "node":
            node = shutil.which("node")
            require(node, "Install Node 18+ or run the Python demo.")
            accounts = [node, "accounts.mjs", project, sys.executable]
        history, orders = [], []
        for day, rows in days.items():
            delivery = dict(delivery="day-" + day, records=rows)
            orders.extend(rows)
            expected = sorted(orders, key=lambda r: r["id"])
            total = sum(Decimal(r["sales"]) for r in expected)
            require(call(shop + ["send"], delivery)["created"], "Missing new sales event.")
            sent = client.relay("shop", "accounts", "orders")
            require(sent == dict(delivered=1, created=1, acknowledged=1), "Sales relay mismatch.")
            interrupted = day == "3"
            if interrupted:
                call(accounts + ["--interrupt"], expected=75)
                # Reopen after the consumer exited. Both the incoming order and
                # its outgoing receipt should be durable before the retry.
                client = Connect.load(project)
                checkpoint = client.monitor(verify=True)["accounts"]["databases"]["app"]
                require(checkpoint["pending"] == 2 and ledger(client, "accounts") == expected,
                        "The interruption did not leave the expected saved work.")
            created = call(accounts)["created"]
            require(created is (not interrupted), "Receipt creation count mismatch.")
            back = client.relay("accounts", "shop", "receipts")
            require(back == sent, "Receipt relay mismatch.")
            require(call(shop + ["verify"], delivery) == delivery, "Incorrect receipt.")
            require(not call(shop + ["send"], delivery)["created"], "A repeated sale created a new event.")
            require(client.relay("shop", "accounts", "orders")["delivered"] == 0,
                    "Repeated work reached the receiver.")
            if day == "5":
                # A delayed retry must use the original event even after the balance changed.
                first = dict(delivery="day-1", records=days["1"])
                require(not call(shop + ["send"], first)["created"], "Day 1 was posted twice.")
            health = client.monitor(verify=True)
            for name, status in health.items():
                balance = client.call(name, "data.answer", dataset="orders", question="Total sales")
                require(Decimal(balance["values"][0]["value"]) == total and balance["rows"] == len(expected),
                        "App balance disagrees with the original CSV.")
                db = status["databases"]
                require(db["app"]["pending"] == 0 and db["app"]["events"] == 2 * int(day),
                        "Missing, pending or duplicate event.")
                require(db["app"]["status"] == db["data"]["status"] == "ok" and
                        db["data"]["records"] == len(expected) and ledger(client, name) == expected,
                        "Stored orders differ from the original rows.")
            history.append(dict(day=int(day), orders=len(rows), day_total=str(
                sum(Decimal(r["sales"]) for r in rows)), cumulative=str(total),
                recovered=interrupted, receipt=delivery["delivery"]))
        branches = client.call("accounts", "data.answer", dataset="orders",
                               question="Total sales by branch")["values"]
        expected_branches = {}
        for row in orders:
            key = row["branch"]
            expected_branches[key] = expected_branches.get(key, Decimal(0)) + Decimal(row["sales"])
        require({b["group"]: Decimal(b["value"]) for b in branches} == expected_branches,
                "Branch amounts disagree with CSV.")
        pending = sum(app["databases"]["app"]["pending"] for app in health.values())
        extra = health["accounts"]["databases"]["app"]["events"] - 2 * len(history)
        return dict(mode=mode, days=history, orders=len(orders), total=str(total), branches=branches,
                    checkpoint_pending=checkpoint["pending"], extra_receipts=extra, pending=pending,
                    checked=health["shop"]["checked_utc"], elapsed=round(perf_counter()-start, 2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--accounts", choices=("python", "node"), default="python")
    parser.add_argument("--open", action="store_true", help="Save a local report and open it.")
    parser.add_argument("--reports", type=Path, default=HERE.parent.parent / "benchmark-results")
    args = parser.parse_args()
    result = run(args.accounts)
    if args.open:
        from report import save
        path = save(result, args.reports)
        print("Verified. Open", path)
        webbrowser.open(path.as_uri())
    else:
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
