"""Build a Windows starter kit from tracked examples and the release wheel."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
VERSION = "2.0.0"
KIT = f"SALT-{VERSION}-Windows"
START = """SALT 2.0.0 for Windows

Extract the entire ZIP into a new writable folder.
Use Python 3.10 or newer with SQLite. Check python --version in PowerShell.

1. Open Validate-Integration.cmd for the shop example. Expect 11 orders and R8,425.50.
2. Open Start-SALT.cmd, choose Compare sales and select Run example.
3. Stop the server with Ctrl+C in its console before closing or copying the folder.

Keep studio-workflows private. Back up existing data before upgrading.
See docs/RELEASE-2.0.0.md for details and docs/RELIABILITY.md for recovery.
"""


def build():
    wheel = DIST / f"khoding_salt_runtime-{VERSION}-py3-none-any.whl"
    kit = DIST / f"{KIT}.zip"
    tracked = subprocess.check_output([
        "git", "ls-files", "-z", "--", "Start-*.cmd", "Validate-Integration.cmd",
        "_salt_compat.py", "salt*.py", "benchmark*.py", "worker_tuning.py",
        "README.md", "ROADMAP.md", "CHANGELOG.md", "SECURITY.md", "TESTING.md",
        "docs", "examples", "integrations"], cwd=ROOT).decode().split("\0")
    with ZipFile(kit, "w", ZIP_DEFLATED) as out, ZipFile(wheel) as package:
        for path in sorted(tracked):
            if Path(path).suffix in {".cmd", ".py", ".md", ".png", ".slt", ".json",
                                     ".mjs", ".psm1", ".csv", ".html"}:
                out.write(ROOT / path, f"{KIT}/{path}")
        for member in package.namelist():
            if member.startswith("salt_runtime/"):
                out.writestr(f"{KIT}/src/{member}", package.read(member))
        out.writestr(f"{KIT}/START-HERE.txt", START.replace("\n", "\r\n"))
    with TemporaryDirectory(prefix="SALT kit ") as folder, ZipFile(kit) as package:
        package.extractall(folder)
        base = Path(folder) / KIT
        for name in ["Start-SALT.cmd", "Start-Builder.cmd", "Validate-Integration.cmd",
                     "salt_studio.py", "examples/connectors/sales.csv"]:
            if not (base / name).is_file():
                raise RuntimeError(f"Missing kit file {name}")
        for args in (["salt_ask.py", "What version is SALT?"], ["salt_kit.py", "demo"],
                     ["examples/handoff/validate.py"]):
            output = subprocess.check_output([sys.executable, "-E", "-s", "-B", *args],
                                             cwd=base, timeout=120)
            if args[0] == "salt_ask.py" and f"version {VERSION}.".encode() not in output:
                raise RuntimeError("Guide version mismatch")
    sums = "".join(f"{sha256(path.read_bytes()).hexdigest()}  {path.name}\n"
                   for path in [wheel, kit])
    (DIST / "SHA256SUMS").write_text(sums, encoding="ascii", newline="\n")
    print(sums)


if __name__ == "__main__":
    build()
