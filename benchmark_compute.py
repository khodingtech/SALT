"""Measure equivalent outcomes using disposable data. Times include SQLite open/close."""
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

import salt_services
from salt_runtime import SALT


def measure(functions, trials=7):
    timings = {name: [] for name in functions}
    names = list(functions)
    reference = None
    for i in range(trials):
        for name in names:
            start = perf_counter()
            result = functions[name]()
            timings[name].append(1000 * (perf_counter() - start))
            if reference is None:
                reference = result
            if result != reference:
                raise AssertionError(f"Different result for {name}")
        names = names[1:] + names[:1]
    return {name: round(median(values), 4) for name, values in timings.items()}


def reports(folder, count):
    salt = SALT(folder)
    csv = "id,branch,units,amount,returns\n" + "".join(
        f"{i},shop{i%12},{i%47},{i%130}.50,{i%4}\n" for i in range(count))
    salt.data.import_csv("sales", csv, key="id", batch_size=500,
                         schema=dict(id="text", branch="text", units="uint",
                                     amount="money", returns="uint"))
    columns = ["units", "amount", "returns"]

    def separate():
        return [salt.data.analyze("sales", c, group_by="branch") for c in columns]

    def summary(mode):
        report = salt.compute.summarize("sales", columns, group_by="branch", use_cache=mode != "off")
        if report["cache"] != mode:
            raise AssertionError(report["cache"])
        return report["results"]

    summary("stored")
    times = measure({"three_calls": separate, "one_pass": lambda: summary("off"),
                     "warm_cache": lambda: summary("hit")})
    values = []
    reference = separate()
    for _ in range(7):
        salt.cache.clear(area="report")
        start = perf_counter()
        result = summary("stored")
        values.append(1000 * (perf_counter() - start))
        if result != reference:
            raise AssertionError("Cache changed result")
    times["cold_cache"] = round(median(values), 4)
    return times


def embeddings(salt, unique):
    texts = [f"Stock alerts for store number {i%unique} require approval." for i in range(120)]

    def batch():
        result = salt.compute.embed_many(texts)
        return [result["vectors"][i] for i in result["positions"]]

    return measure({"single_calls": lambda: [salt.rag.embed(t) for t in texts], "batch": batch})


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        print(json.dumps(dict(unit="median milliseconds", trials=7,
                              rows_10=reports(root/"small", 10),
                              rows_10000=reports(root/"large", 10000),
                              texts_120_unique=embeddings(SALT(root), 120),
                              texts_120_with_12_unique=embeddings(SALT(root), 12)), indent=2))
