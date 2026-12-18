"""Resolve all legacy names to a single copy of the checkout's runtime."""
from importlib import import_module
from pathlib import Path
import sys

# Bootstrap once under the module import lock. Leave no checkout path behind.
source = str(Path(__file__).resolve().parent / "src")
sys.path.insert(0, source)
try:
    import_module("salt_runtime")
finally:
    sys.path.remove(source)


def legacy(name, target):
    module = import_module("salt_runtime." + target)
    if name == "__main__":
        if hasattr(module, "cli"):
            module.cli()
    else:
        sys.modules[name] = module
