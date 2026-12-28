"""A shop can use just the persistent settings service without starting Studio."""
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from salt_runtime import SALT

    shop = SALT(sys.argv[1] if len(sys.argv) > 1 else "demo-shop")
    record = shop.state.get("receipt-settings")
    if record is None:
        shop.state.put("receipt-settings", {"currency": "ZAR", "print_copy": True},
                       expected_version=0)
        print("Saved receipt settings.")
    else:
        print("Loaded saved settings:", record["value"])
    print("Product labels:", shop.jobs.transform("uppercase", ["paint", "bolts"])["results"])
