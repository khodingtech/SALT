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


def benchmark_summary():
    size = 100000
    raw = ("group,units\n" + "".join(f"{i%100},{i%10}.25\n" for i in range(size))).encode()
    samples = []
    for _ in range(5):
        start = time.perf_counter()
        result = project(raw, "csv", "units", "summary", group_by="group", output="json")
        samples.append(time.perf_counter()-start)
        rows = json.loads(result["source"])
        if len(rows) != 100 or any(row["sum"] != str((i%10)*1000+250)
                                    or row["count"] != 1000 for i, row in enumerate(rows)):
            raise RuntimeError("grouped totals mismatch")
    print(json.dumps(dict(operation="summary", rows=size, groups=len(rows),
                          median_ms=round(statistics.median(samples)*1000, 2))))


if __name__ == "__main__":
    benchmark()
    benchmark_summary()
