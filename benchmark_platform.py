"""Compare equal outputs for event writes and stock analysis. No network required."""
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

import salt_services
from salt_runtime import SALT


def compare(single, bulk, trials=5):
    times = [[], []]
    for i in range(trials):
        results = [None, None]
        for mode in (i % 2, 1 - (i % 2)):
            start = perf_counter()
            results[mode] = (single, bulk)[mode](i)
            times[mode].append(1000 * (perf_counter() - start))
        if results[0] != results[1]:
            raise AssertionError("Different results between methods")
    baseline, improved = map(median, times)
    return {"trials": trials, "baseline_ms": round(baseline, 3),
            "new_ms": round(improved, 3), "ratio": round(baseline / improved, 2)}


def benchmark(folder):
    items = [dict(topic="reading", event_id=str(i), payload={"temperature": i/100})
             for i in range(200)]

    def single(i):
        events = SALT(folder/f"single-{i}").events
        return [events.publish(**e) for e in items]

    def bulk(i):
        return SALT(folder/f"bulk-{i}").events.publish_many(items)

    data = SALT(folder/"analysis").data
    text = "sku,units\n" + "".join(f"{i},{i%100}\n" for i in range(10000))
    data.import_csv("stock", text, key="sku", schema={"sku": "text", "units": "uint"})

    def paged(i):
        after = 0
        values = []
        while True:
            rows = data.rows("stock", after=after, limit=50)
            if not rows:
                break
            values.extend(r["values"]["units"] for r in rows)
            after = rows[-1]["sequence"]
        return dict(group=None, count=len(values), minimum=str(min(values)),
                    maximum=str(max(values)), total=str(sum(values)),
                    mean=format(sum(values)/len(values), ".4f"))

    def analyze(i):
        return data.analyze("stock", "units")["groups"][0]

    return {"200_events_single_vs_one_transaction": compare(single, bulk),
            "10000_rows_paged_vs_one_scan": compare(paged, analyze)}


if __name__ == "__main__":
    with TemporaryDirectory() as root:
        print(json.dumps(benchmark(Path(root)), indent=2))
