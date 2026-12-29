"""Build, extract and test the portable simulation in a temporary working directory."""
import argparse
from io import BytesIO
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "pump"
START = """@echo off
setlocal
cd /d "%~dp0"
python -I -S -B Pump.pyz --open
if errorlevel 1 (
  echo Use Python 3.10 or newer with SQLite. You can also open SALT-Pump.html.
  pause
)
"""


def build(dest):
    payload = BytesIO()
    with ZipFile(payload, "w", ZIP_DEFLATED) as z:
        for path in sorted((ROOT / "src" / "salt_runtime").rglob("*.py")):
            z.write(path, path.relative_to(ROOT / "src").as_posix())
        z.write(DEMO / "demo.py", "pump_example/__init__.py")
        z.write(DEMO / "dashboard.html", "pump_example/dashboard.html")
        z.writestr("__main__.py", "from pump_example import main\nmain()\n")
    with ZipFile(dest, "x", ZIP_DEFLATED) as z:
        z.writestr("SALT-Pump/Pump.pyz", payload.getvalue())
        z.writestr("SALT-Pump/Start-Pump.cmd", START.replace("\n", "\r\n"))
        z.write(DEMO / "README.md", "SALT-Pump/README.txt")
        with tempfile.TemporaryDirectory() as tmp:
            program = Path(tmp) / "Pump.pyz"
            program.write_bytes(payload.getvalue())
            subprocess.run([sys.executable, "-I", "-S", "-B", str(program)],
                           cwd=tmp, check=True, timeout=60)
            z.write(Path(tmp) / "benchmark-results/SALT-Pump.html", "SALT-Pump/SALT-Pump.html")


PROBE = """
<script>
(() => {
 const el=id=>document.getElementById(id);
 const select=id=>document.querySelector('[data-name="'+id+'"]').click();
 const sample=n=>{el('position').value=n;el('position').dispatchEvent(new Event('input'))};
 const has=word=>el('badge').textContent===word;
 if (!has('Alert open') || !el('plot').querySelector('circle')) return;
 el('play').click();if(el('play').textContent!=='Pause')return;
 el('play').click();el('prev').click();if(!has('Watch'))return;
 el('next').click();sample(10);if(!has('Recovered'))return;
 select('flow');sample(6);if(!has('Alert open')||el('metric').textContent!=='Water flow')return;
 select('spike');sample(7);if(!has('Normal')||el('count').textContent!=='0 messages')return;
 select('signal');sample(6);if(el('t').textContent!=='No data'||el('log').children.length!==2)return;
 sample(9);if(!has('Recovered')||el('log').children.length!==4)return;
 el('checks').open=true;
 if(el('results').rows.length!==4||document.documentElement.scrollWidth>innerWidth)return;
 el('reset').click();if(el('position').value!=='1')return;
 document.body.dataset.checked='pass';
})();
</script></html>"""


def browser_check(folder):
    # Reuse Windows browser discovery from the integration qualification.
    import os
    import shutil
    browser = (shutil.which("chrome") or shutil.which("msedge") or
               next((str(path) for base in ("ProgramFiles", "ProgramFiles(x86)")
                     for app in ("Google/Chrome/Application/chrome.exe",
                                 "Microsoft/Edge/Application/msedge.exe")
                     if (path := Path(os.environ.get(base, "")) / app).is_file()), None))
    if not browser:
        raise RuntimeError("This optional browser check requires Chrome or Edge.")
    page = folder / "probe.html"
    html = (folder / "SALT-Pump.html").read_text(encoding="utf-8")
    page.write_text(html.replace("</html>", PROBE), encoding="utf-8")
    for width in (390, 1366):
        output = subprocess.check_output([
            browser, "--headless=new", "--no-first-run", "--disable-background-networking",
            "--disable-gpu", "--dump-dom", f"--window-size={width},850",
            "--user-data-dir=" + str(folder / str(width)), page.as_uri()],
            stderr=subprocess.DEVNULL, timeout=40)
        if b'data-checked="pass"' not in output:
            raise RuntimeError(f"Pump dashboard check failed at {width}")
    print("::notice::Pump controls, signal gaps and recovery passed at both widths")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="SALT pump ", ignore_cleanup_errors=True) as tmp:
        dest = args.output or Path(tmp) / "SALT-Pump.zip"
        build(dest)
        with ZipFile(dest) as z:
            z.extractall(tmp)
        folder = Path(tmp) / "SALT-Pump"
        subprocess.run([sys.executable, "-I", "-S", "-B", "Pump.pyz"],
                       cwd=folder, check=True, timeout=60)
        if ((folder / "SALT-Pump.html").read_text(encoding="utf-8") !=
                (folder / "benchmark-results/SALT-Pump.html").read_text(encoding="utf-8")):
            raise RuntimeError("Portable replay differs after extraction.")
        if args.browser:
            browser_check(folder)
