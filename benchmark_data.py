"""Measure a disposable offline CSV import and repeat using only the standard library."""
import json
from tempfile import TemporaryDirectory
from time import perf_counter

import salt_services
from salt_runtime import SALT


def main():
    text = "id,label,units,price\n" + "".join(
        f"{i:06},Product {i},{i%50},24.50\n" for i in range(10000))
    params = dict(dataset="products", text=text, key="id",
                  schema={"id": "text", "label": "text", "units": "uint", "price": "money"})
    with TemporaryDirectory() as folder:
        data = SALT(folder).data
        for mode, expected in (("fresh", 10000), ("repeat", 0)):
            start = perf_counter()
            report = data.import_csv(**params)
            seconds = perf_counter() - start
            if (report["newly_processed"], report["inserted"], report["rejected"]) != (expected, 10000, 0):
                raise RuntimeError(report)
            print(json.dumps(dict(mode=mode, elapsed_seconds=round(seconds, 4), **report)))


if __name__ == "__main__":
    main()
