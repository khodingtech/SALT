"""Self-contained, script-free HTML for local SALT checks and the fictional demo."""
from html import escape

HELP = {
    "event_backlog": "Check that the receiving app is processing and confirming its messages.",
    "disk_low": "Less than 256 MiB is free. Make space before importing more data.",
    "incomplete_imports": "Resume interrupted imports with the same file and settings.",
    "import_issues": "Review rejected rows with data.issues. Past issues remain visible.",
    "invalid_folder": "Check that the configured folder points to a directory.",
}
LABELS = {"app": "Messages & state", "knowledge": "Knowledge", "data": "Data", "jobs": "Jobs"}
STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f4f6f8;color:#132e39;font:16px/1.5 system-ui,sans-serif}
main{max-width:1060px;padding:32px 4%;margin:auto}header,summary,.row{display:flex;align-items:center;
justify-content:space-between;gap:12px}header{border-bottom:1px solid #cedade;padding-bottom:18px}
strong{letter-spacing:.08em}strong span{color:#107665}h1{font-size:clamp(1.8rem,5vw,2.6rem);
letter-spacing:-.045em;margin:28px 0 4px;line-height:1.15}h2,h3,p{margin:0}h2{font-size:1.25rem}
h3{font-size:1.05rem;margin:8px 0}p,small,footer{color:#496470}small,footer{font-size:.86rem}
section,article{border:1px solid #d6e0e4;background:white;border-radius:14px;padding:20px;
overflow-wrap:anywhere}section{margin:14px 0}.grid{display:grid;grid-template-columns:repeat(3,1fr);
gap:12px;margin:24px 0 32px}article:first-child{background:#133848;color:white}
article:first-child p{color:#d1e5e9}article:first-child strong{color:#7de3c2}article strong{
color:#06725e;font-size:.78rem}.badge{font-size:.85rem;border-radius:50px;background:#e7eef2;
color:#304a59;padding:4px 12px;flex-shrink:0}.ok{background:#dcf5eb;color:#09654f}
.attention{background:#fff1ca;color:#8a4608}.scroll{overflow:auto}table{width:100%;font-size:.9rem;
border-collapse:collapse;text-align:left;margin:14px 0}th,td{padding:10px;border-bottom:1px solid #e0eaed}
thead{background:#f2f6f8}summary{justify-content:flex-start;cursor:pointer;display:list-item;
font-weight:600}details{margin-top:12px}code{display:inline-block;margin:8px 5px 0 0;
background:#f1f6f7;padding:3px 6px;border-radius:5px;color:#235362}footer{margin:18px 0}
@media(max-width:680px){.grid{grid-template-columns:1fr}main{padding:20px 4%}section,article{padding:16px}
header{font-size:.87rem}.row{flex-wrap:wrap}header small{text-align:right}}
@media print{article,section{break-inside:avoid}body{background:white}.grid{display:block}}
"""


def _story(example):
    item = example["low_stock"]
    count = sum(g["count"] for g in example["stock"])
    sent = example["delivery"]
    guidance = example["guidance"]
    answer = guidance["answer"] or "No matching passage found."
    source = ", ".join(escape(c["source"]) for c in guidance["citations"])
    compute = example["compute"]
    sold = sum(int(g["total"]) for g in compute["sold"])
    repeat = ("SALT Cache reused the saved report." if compute["cache"] == "hit"
              else "SALT recalculated the report.")
    return f"""<div class="grid">
    <article><strong>01 / SALT DATA</strong><h3>{escape(item['item'])} · {item['quantity']} left</h3>
    <p>The shop checked {count} stock items and found the one with the fewest units.</p></article>
    <article><strong>02 / SALT CONNECT</strong><h3>Shop → Desk</h3>
    <p>The desk received {sent['delivered']} alert. The shop marked {sent['acknowledged']} as sent
    after the desk saved it.</p></article>
    <article><strong>03 / LOCAL SEARCH</strong><h3>What should staff do?</h3>
    <p>{escape(answer)}</p><small>{source}</small></article></div>
    <section><h2>Stock and sales in one pass</h2>
    <p>SALT Compute read {compute['first_scan']} rows to total stock and sales by category.
    The shop sold {sold} units. {repeat} Rows scanned on the second request
    <b>{compute['repeat_scan']}</b>.</p></section>"""


def _access(methods):
    if not methods:
        return ""
    tags = "".join(f"<code>{escape(m)}</code>" for m in methods)
    return f"<details><summary>Connect permissions ({len(methods)})</summary>{tags}</details>"


def _percent(value):
    return "unavailable" if value is None else f"{value}%"


def _product(name, snap, methods):
    if snap is None:
        return f"""<section><div class="row"><h2>{escape(name)}</h2>
        <span class="badge">Monitoring off</span></div>
        <p>This product does not allow monitor.snapshot. No checks ran.</p>{_access(methods)}</section>"""
    status = snap["status"]
    title = {"attention": "Needs attention", "ok": "No warnings", "idle": "No databases yet"}[status]
    warnings = []
    for alert in snap["alerts"]:
        service = LABELS.get(alert.removesuffix("_unavailable"), "Database")
        hint = HELP.get(alert, f"{service} could not be checked. Review file access and database format.")
        warnings.append(f"<p>{escape(hint)}</p>")
    rows = []
    for key, stats in snap["databases"].items():
        detail = " · ".join(f"{k.replace('_', ' ')} {v:,}" for k, v in stats.items()
                            if k not in ("bytes", "status"))
        size = f"{stats['bytes']:,}" if "bytes" in stats else "—"
        rows.append(f"<tr><th>{LABELS[key]}</th><td>{escape(stats['status'].replace('_', ' '))}</td>"
                    f"<td>{escape(detail) or '—'}</td><td>{size}</td></tr>")
    host = snap["host"]
    free = host["free_bytes"]
    disk = "unavailable" if free is None else f"{free/1024**3:.1f} GiB"
    check = "SQLite quick check requested" if snap["verification_requested"] else "Basic check"
    return f"""<section><div class="row"><h2>{escape(name)}</h2><b class="badge {status}">{title}</b></div>
    {''.join(warnings)}<div class="scroll"><table><thead><tr><th>Service</th><th>Status</th>
    <th>Activity</th><th>Bytes</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
    <small>{check} · Host CPU {_percent(host['cpu'])} · RAM {_percent(host['ram'])}
    · Disk free {disk}</small>{_access(methods)}</section>"""


def html_report(report, *, permissions=None, example=None):
    """Only the isolated demo passes fictional business data to the renderer."""
    permissions = permissions or {}
    names = dict.fromkeys([*permissions, *report])
    cards = "".join(_product(n, report.get(n), permissions.get(n)) for n in names)
    checked = max((s["checked_utc"] for s in report.values()), default="")
    when = escape(checked.replace("T", " ").replace("+00:00", " UTC"))
    if example:
        title = "From low stock to a staff alert"
        note = "Offline demo with fictional data. SALT ran two local apps and searched a handbook."
        story = _story(example) + "<h2>Product health</h2>"
    else:
        title = "Product health"
        note = f"Monitoring enabled for {len(report)} of {len(names)} products."
        story = ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>SALT Monitor · {title}</title><style>{STYLE}</style></head><body><main>
    <header><strong>SALT <span>Monitor</span></strong><small>{when}</small></header>
    <h1>{title}</h1><p>{note}</p>{story}{cards}
    <footer>Local snapshot · Run again to refresh. Unused services have no saved database yet.
    Pending messages are waiting for confirmation.</footer></main></body></html>"""
