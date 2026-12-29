"""Read the fictional export with the local Python package."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))
from salt_runtime import SALT


def run():
    app = SALT(HERE / "var/shop")
    text = (HERE / "orders.csv").read_text(encoding="utf-8")
    return app.sales.analyze(text)


if __name__ == "__main__":
    report = run()
    if report["rejected"]:
        raise SystemExit("Check the file before using totals.")
    print(f'{report["inserted"]} orders earned R{report["sales"]}.')
