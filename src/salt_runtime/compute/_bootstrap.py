"""Resolve the same package in spawned workers, even in an uninstalled checkout."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
