"""Compare equal outputs for event writes and stock analysis. No network required."""
import json
from unittest.mock import patch
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

import salt_services
from salt_runtime import SALT, Connect
from salt_runtime.services.storage import Events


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

    # Compare the same 50-event transfer, including destination writes, with
    # the former per-message source commits and the new single acknowledgement.
    networks = {}
    for mode in ("single", "batch"):
        for i in range(5):
            path = folder / f"relay-{mode}-{i}"
            router = Connect().register("meter", path/"meter").register("desk", path/"desk")
            router.call("meter", "events.publish_many", events=items[:50])
            networks[mode, i] = router

    def transfer(mode, i):
        router = networks[mode, i]
        original = Events._ack_many
        def separate(events, ids):
            return sum(original(events, [key]) for key in ids)
        with patch.object(Events, "_ack_many", separate if mode == "single" else original):
            receipt = router.relay("meter", "desk", "reading", limit=50)
        return (receipt, router.call("meter", "events.pending", limit=50),
                router.call("desk", "events.pending", limit=50))

    return {"50_events_relay_individual_vs_batched_ack": compare(
                lambda i: transfer("single", i), lambda i: transfer("batch", i)),
            "200_events_single_vs_one_transaction": compare(single, bulk),
            "10000_rows_paged_vs_one_scan": compare(paged, analyze)}


if __name__ == "__main__":
    with TemporaryDirectory() as root:
        print(json.dumps(benchmark(Path(root)), indent=2))
