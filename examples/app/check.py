"""Run the bundled shop, optionally comparing the complete Node reply."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from demo import run


def check():
    report = run()
    if (report["rejected"] or report["sales"] != "3900.50" or report["inserted"] != 3
            or report["total"] != 4 or report["duplicates"] != 1 or
            report["values"] != [{"group": "Acornhoek", "value": "2100.50", "count": 2}]):
        raise RuntimeError("Unexpected values. Check that the bundled orders.csv has not changed.")
    print("SALT | Sample shop")
    print("Python passed. Four rows, three unique orders, one repeat.")
    print("Total sales R3,900.50. Acornhoek leads with R2,100.50.")
    node = shutil.which("node")
    if node:
        raw = subprocess.check_output([node, str(HERE / "demo.mjs")], timeout=30,
                                      env=dict(os.environ, SALT_PYTHON=sys.executable))
        if json.loads(raw) != report:
            raise RuntimeError("JavaScript and Python reports differ.")
        print("Node.js passed. Both apps returned the same full report.")
    elif "--require-node" in sys.argv:
        raise RuntimeError("Node.js is required for the cross-language check.")
    else:
        print("JavaScript skipped. Node.js is optional for Python users.")


if __name__ == "__main__":
    check()
