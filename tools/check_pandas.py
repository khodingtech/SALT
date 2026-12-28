"""Optional integration check. Run with Pandas and SALT installed."""
from pathlib import Path
from tempfile import TemporaryDirectory
import pandas as pd

from salt_runtime import SALT


with TemporaryDirectory() as tmp:
    data = SALT(Path(tmp)/"test").data
    frame = pd.DataFrame({"sku": ["001", "002", "003"], "sales": ["9.99", "7.01", "6.50"],
                          "units": pd.array([2, 5, None], dtype="Int64")})
    cfg = dict(schema={"sku":"text", "sales":"money", "units":"uint"}, key="sku")
    result = data.import_frame("shop", frame, **cfg)
    assert result["inserted"] == 2 and result["rejected"] == 1
    assert data.import_frame("shop", frame, **cfg)["newly_processed"] == 0
    pages = list(data.frames("shop", page_size=1))
    assert len(pages) == 2 and pages[0].iloc[0]["sku"] == "001"
    assert pd.concat(pages)["units"].sum() == 7
    assert data.answer("shop", "Total sales")["values"][0]["value"] == "17.00"
    print("Pandas round trip and rejected-row check passed", pd.__version__)
