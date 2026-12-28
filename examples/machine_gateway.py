"""Simulated equipment telemetry. No device access, commands or networking."""
from pathlib import Path
import sys

if __name__ == "__main__":
    # Use the package beside this example when run from the repository.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from salt_runtime import SALT

    salt = SALT(sys.argv[1] if len(sys.argv) > 1 else "demo-data")
    for seq, temperature in enumerate([19.2, 19.6, 20.1], start=1):
        receipt = salt.events.publish("sensor.temperature", f"sample-{seq}",
                                      {"sensor": "A", "celsius": temperature})
        print(f"Reading {seq}:", "saved" if receipt["created"] else "already recorded")
    print("Waiting for the app:", len(salt.events.pending()))
