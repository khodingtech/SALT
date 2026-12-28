"""Self-contained report. Render only after reconciliation has succeeded."""
from decimal import Decimal
from html import escape
import json
from pathlib import Path
from tempfile import NamedTemporaryFile


def money(value):
    return f"R{Decimal(value):,.2f}"


def render(result):
    language = "JavaScript" if result["mode"] == "node" else "Python"
    days = result["days"]
    largest = max(Decimal(r["day_total"]) for r in days) or 1
    rows = []
    for r in days:
        badge = '<b class="retry">Restarted</b>' if r["recovered"] else '<b>Matched</b>'
        width = 100 * Decimal(r["day_total"]) / largest
        rows.append(f"""<tr><th>Day {int(r['day'])}</th><td>{int(r['orders'])}</td>
        <td><i><span style="width:{width:.1f}%"></span></i>{money(r['day_total'])}</td>
        <td>{money(r['cumulative'])}</td><td>{badge}</td></tr>""")
    branches = "".join(f'<li>{escape(b["group"])}<strong>{money(b["value"])}</strong></li>'
                       for b in result["branches"])
    return (Path(__file__).with_name("report.html").read_text(encoding="utf-8")
            .replace("@LANG@", language).replace("@TOTAL@", money(result["total"]))
            .replace("@ORDERS@", str(int(result["orders"]))).replace("@DAYS@", str(len(days)))
            .replace("@PENDING@", str(int(result["pending"])))
            .replace("@EXTRA@", str(int(result["extra_receipts"])))
            .replace("@TIME@", escape(result["checked"][:16].replace("T", " ")))
            .replace("@TABLE@", "".join(rows)).replace("@BRANCHES@", branches)
            .replace("@EVIDENCE@", escape(json.dumps(result, indent=2))))


def save(result, folder):
    folder.mkdir(exist_ok=True, parents=True)
    with NamedTemporaryFile("w", dir=folder, prefix="SALT-check-", suffix=".html",
                            encoding="utf-8", delete=False) as f:
        f.write(render(result))
        return Path(f.name).resolve()
