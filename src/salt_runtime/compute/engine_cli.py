"""Local CSV analysis and reproducible SALT Engine comparisons."""
import argparse
import html
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory, NamedTemporaryFile
import webbrowser

from .engine import Engine, MIB, _resources
from ..shield.validation import integer

COLUMNS = {"sales": "money", "units": "uint"}
BRANCHES = ["Acornhoek", "Polokwane", "Tzaneen", "Mbombela"]


def _sample(path, rows):
    expected = {branch: [0, 0, 0] for branch in BRANCHES}
    with path.open("w", encoding="utf-8", newline="") as f:
        f.write("id,branch,sales,units\n")
        for i in range(rows):
            branch = BRANCHES[i % 4]
            amount = (i * 37) % 100000
            units = i % 7 + 1
            f.write(f"{i},{branch},{amount//100}.{amount%100:02d},{units}\n")
            sums = expected[branch]
            sums[0] += 1
            sums[1] += amount
            sums[2] += units
    return expected


def benchmark(rows=250000, trials=3):
    integer("rows", rows, low=100, high=5000000)
    integer("trials", trials, high=7)
    _resources()  # Load the shared host counters before comparing runs.
    modes = [1, 2, "auto"]
    samples = {mode: [] for mode in modes}
    reference = None
    with TemporaryDirectory(prefix="salt-bench-") as tmp:
        path = Path(tmp)/"sales.csv"
        expected = _sample(path, rows)
        for _ in range(trials):
            for mode in modes:
                report = Engine.summarize_csv(path, COLUMNS, group_by="branch", workers=mode)
                outputs = report.pop("results")
                if reference is None:
                    reference = outputs
                    actual = {v["group"]: [v["count"], int(v["total"].replace(".", ""))]
                              for v in outputs["sales"]}
                    for v in outputs["units"]:
                        actual[v["group"]].append(int(v["total"]))
                    if actual != expected:
                        raise RuntimeError("Generated totals did not match.")
                if reference != outputs or report["rows"] != rows:
                    raise RuntimeError("The processing modes returned different results.")
                samples[mode].append(report)
            modes = modes[1:] + modes[:1]
    runs = []
    for mode, values in samples.items():
        seconds = median(v["seconds"] for v in values)
        runs.append(dict(mode=str(mode), seconds=seconds, rows_per_second=round(rows/seconds),
                         workers=sorted({v["plan"]["workers"] for v in values}), samples=values))
    return dict(rows=rows, trials=trials, identical=True, runs=runs, source_bytes=report["source_bytes"])


def _page(data):
    size = data["source_bytes"]/MIB
    rows = data["rows"]
    if "runs" in data:
        runs = data["runs"]
        best = max(runs, key=lambda r: r["rows_per_second"])
        top = best["rows_per_second"]
        names = {"1":"One worker", "2":"Two requested", "auto":"Automatic"}
        chart = ""
        for r in runs:
            speed = r["rows_per_second"]
            label = names[r["mode"]]
            actual = ", ".join(str(n) for n in r["workers"])
            samples = r["samples"]
            def peak(values):
                n = max((v for v in values if v), default=0)
                return f"{n/MIB:.1f} MiB" if n else "—"
            parent = peak(v["parent_peak_bytes"] for v in samples)
            worker = peak(n for v in samples for n in v["worker_peaks_bytes"])
            chart += f"""<section><header><b>{label}</b><strong>{speed:,} rows/s</strong></header>
            <div class="track"><div style="width:{100*speed/top:.2f}%"></div></div>
            <small>{r['seconds']:.3f} s · Worker setting {actual} · Parent peak {parent} · Largest child peak {worker}</small></section>"""
        detail = f"""<h1>Local performance</h1>
        <p>{rows:,} fictional orders · {size:.2f} MiB · Median of {data['trials']} trials per mode</p>
        <article><small>FASTEST ON THIS RUN</small><h2>{names[best['mode']]} · {top:,} rows/s</h2>
        All modes agreed on every result. Branch totals also matched the generated orders.</article>
        {chart}<p>Automatic mode used this rule on its last trial</p>
        <b>{html.escape(runs[-1]['samples'][-1]['plan']['reason'].capitalize())}</b>
        <p>Times include reading, calculating and starting and stopping workers. File generation is excluded.
        Peaks are process lifetime high-water marks observed so far, not simultaneous memory usage.
        A dash means no reading or no child process. Other apps and disk caching can affect results.</p>"""
    else:
        detail = f"""<h1>CSV summary</h1><p>{rows:,} rows · {size:.2f} MiB · {data['seconds']:.3f} s
        · {data['plan']['workers']} worker setting</p><p>Every row counts, including duplicate IDs.</p>"""
        for name, values in data["results"].items():
            detail += f"<h2>{html.escape(name)}</h2><section><table><tr><th>Group</th><th>Count</th><th>Total</th><th>Mean</th></tr>"
            for v in values:
                group = html.escape(v["group"] or "All")
                detail += f"<tr><td>{group}</td><td>{v['count']:,}</td><td>{v['total']}</td><td>{v['mean']}</td></tr>"
            detail += "</table></section>"
    return """<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>SALT Engine · Local report</title><style>
    body{font:16px/1.5 system-ui;color:#163441;margin:0;background:#f2f6f7}
    main{max-width:790px;margin:auto;padding:4vw}h1{font-size:clamp(30px,5vw,46px);letter-spacing:-.04em;margin:14px 0 0}
    h2{margin:6px 0;font-size:24px}p,small{color:#506371}article,section{border-radius:16px;margin:14px 0;padding:22px}
    article{background:#102e3a;color:white}article small{color:#89efd2;letter-spacing:.12em}
    section{background:white;overflow:auto}strong{color:#00735f}header{display:flex;justify-content:space-between;flex-wrap:wrap}
    .track{background:#e4f0ef;height:12px;margin:12px 0;border-radius:10px}.track div{background:#008976;height:100%;border-radius:10px}
    table{width:100%;text-align:right;border-collapse:collapse}td,th{padding:10px;border-bottom:1px solid #dbe8eb}
    td:first-child,th:first-child{text-align:left;overflow-wrap:anywhere}</style>
    <main><strong>SALT &nbsp; / &nbsp; ENGINE</strong>""" + detail + "</main></html>"


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    bench = sub.add_parser("benchmark")
    bench.add_argument("--rows", type=int, default=250000)
    bench.add_argument("--trials", type=int, default=3)
    summary = sub.add_parser("summary")
    summary.add_argument("path")
    summary.add_argument("--column", action="append", help="Repeat FIELD=money, FIELD=int or FIELD=uint")
    summary.add_argument("--group", default="branch", help="Use - for an overall total")
    summary.add_argument("--workers", choices=["auto","1","2","3","4"], default="auto")
    for cmd in (bench, summary):
        cmd.add_argument("--open", action="store_true", help="Save and open a local HTML report")
    args = parser.parse_args()
    try:
        if args.action == "benchmark":
            result = benchmark(args.rows, args.trials)
        else:
            columns = {}
            for item in args.column or []:
                name, _, kind = item.rpartition("=")
                if not name or name in columns:
                    raise ValueError("Use one FIELD=TYPE per column.")
                columns[name] = kind
            result = Engine.summarize_csv(args.path, columns or COLUMNS,
                      group_by=None if args.group == "-" else args.group,
                      workers=args.workers if args.workers == "auto" else int(args.workers))
        if args.open:
            folder = Path("benchmark-results")
            folder.mkdir(exist_ok=True)
            with NamedTemporaryFile("w", encoding="utf-8", dir=folder, prefix="SALT-",
                                    suffix=".html", delete=False) as f:
                f.write(_page(result))
            print(f"Saved {f.name}", flush=True)
            webbrowser.open(Path(f.name).resolve().as_uri())
        else:
            print(json.dumps(result, indent=2))
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
