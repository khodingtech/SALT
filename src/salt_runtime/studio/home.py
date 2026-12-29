"""Small, fixed offline demonstrations. Never use the operator's data directory."""
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from .. import __version__
from ..core.serial import execute
from ..services import SALT, kit, structure

TEMPLATES = ("business", "documents", "machine")
TASKS = TEMPLATES + ("connect", "resume")


def catalog():
    return dict(version=__version__, methods=SALT.catalog(),
                samples={task: structure.template(task)[1] for task in TEMPLATES})


def run(task):
    """Only the two fixed examples outside the builder need a separate runner."""
    if task == "connect":
        report = kit.demo()
        # Keep host resource metrics and absolute paths out of the response.
        return {key: report[key] for key in ("low_stock", "delivery", "compute", "guidance")}
    if task == "resume":
        with TemporaryDirectory(prefix="salt-resume-") as folder:
            job = Path(folder) / "labels.slt"
            db = Path(folder) / "labels.db"
            job.write_text(json.dumps(dict(version=1, operation="uppercase",
                                           items=["Acornhoek", "Polokwane", "Tzaneen"])), encoding="utf-8")
            first = execute(job, db, max_items=1)
            second = execute(job, db)
            third = execute(job, db)
            return dict(first=first["newly_processed"], resumed=second["newly_processed"],
                        repeated=third["newly_processed"], labels=second["results"])
    raise ValueError("Unknown demonstration.")


START = r"""@echo off
setlocal
cd /d "%~dp0"
if exist "..\src\salt_runtime\__init__.py" set "PYTHONPATH=%~dp0..\src"
python -B main.py
if errorlevel 1 echo Extract this project beside Start-SALT.cmd or install SALT in your Python environment.
pause
"""


def starter(kind):
    """Use only reviewed templates, with no browser inputs or workspace paths."""
    if kind not in TEMPLATES:
        raise ValueError("Unknown project.")
    data = BytesIO()
    with TemporaryDirectory(prefix="salt-starter-") as tmp:
        folder = Path(tmp) / ("salt-" + kind)
        structure.create(folder, kind)
        with ZipFile(data, "w", ZIP_DEFLATED) as archive:
            archive.writestr(folder.name + "/Run-Project.cmd", START.replace("\n", "\r\n"))
            for file in sorted(folder.rglob("*")):
                if file.is_file():
                    archive.write(file, file.relative_to(tmp).as_posix())
    return data.getvalue()
