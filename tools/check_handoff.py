"""Optional Node and browser qualification on the Windows test runner."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples" / "handoff"))
from report import render
from validate import run


def check():
    result = run("node")
    assert result["total"] == "8425.50" and result["orders"] == 11
    print("::notice::Python shop and Node accounts verified five days, interruption and late replay")
    browser = (shutil.which("chrome") or shutil.which("msedge") or
               next((str(file) for base in ("ProgramFiles", "ProgramFiles(x86)")
                     for app in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")
                     if (file := Path(os.environ.get(base, ""))/app).is_file()), None))
    if not browser:
        raise RuntimeError("The optional report check needs Chrome or Edge.")
    # Only the temporary test copy contains a script. Delivered reports are static.
    probe = """<script>
    document.querySelector("summary").click();
    if (document.querySelector("details").open &&
        document.querySelectorAll("tbody tr").length === 5 &&
        document.querySelector(".retry").textContent === "Restarted" &&
        document.documentElement.scrollWidth <= innerWidth) {
      document.body.dataset.verified = "yes";
    }
    </script>"""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        path = Path(tmp)/"report.html"
        path.write_text(render(result).replace("</html>", probe + "</html>"), encoding="utf-8")
        for width in [390, 1200]:
            output = subprocess.check_output([browser, "--headless=new", "--no-first-run",
                "--disable-background-networking", "--disable-gpu", "--dump-dom",
                f"--window-size={width},950", "--user-data-dir=" + str(Path(tmp)/str(width)),
                path.as_uri()], stderr=subprocess.DEVNULL, timeout=35)
            assert b'data-verified="yes"' in output, f"Report check failed at {width}"
    print("::notice::Integration report layout, rows and details checked at two window sizes")


if __name__ == "__main__":
    check()
