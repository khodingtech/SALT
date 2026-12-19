"""Time in-memory projection separately from I/O and SALT execution."""
import json
import statistics
import time

from salt_data import project


def benchmark():
    for kind, size in (("csv", 100000), ("json", 40000)):
        rows = [{"region": str(i % 2), "name": f"shop-{i}"} for i in range(size)]
        if kind == "csv":
            raw = ("region,name\n"+"".join(f"{r['region']},{r['name']}\n" for r in rows)).encode()
        else:
            raw = json.dumps(rows).encode()
        expected = [row["name"] for row in rows if row["region"] == "1"]
        samples = []
        for _ in range(5):
            start = time.perf_counter()
            result = project(raw, kind, "name", where="region", equals="1")
            samples.append(time.perf_counter()-start)
            if json.loads(result["source"])["items"] != expected:
                raise RuntimeError("projection mismatch")
        elapsed = statistics.median(samples)
        print(json.dumps(dict(format=kind, rows=size, selected=len(expected),
                              median_ms=round(elapsed*1000, 2), rows_per_second=round(size/elapsed))))


if __name__ == "__main__":
    benchmark()
