from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import subprocess
import sys
from functools import wraps
from unittest.mock import patch

import salt_services
from salt_runtime import SALT
from salt_runtime.compute import engine
from salt_runtime.compute.engine_cli import benchmark, _page

ROOT = Path(__file__).resolve().parents[1]
SALES = {"sales": "money", "units": "uint"}


def isolated_spawn_test(method):
    """An unguarded external test runner must not execute again in Windows workers."""
    @wraps(method)
    def wrapper(self):
        if getattr(sys.modules["__main__"], "__spec__", None) is None:
            subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests",
                            "-p", "test_engine.py", "-k", method.__name__],
                           cwd=ROOT, check=True, timeout=60)
        else:
            method(self)
    return wrapper


class EngineTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / "sales.csv"
        self.app = SALT(self.root/"app")

    def summary(self, workers="auto"):
        return self.app.engine.summarize_csv(self.file, SALES, group_by="branch", workers=workers)

    def test_matches_compute(self):
        raw = (ROOT/"examples/connectors/sales.csv").read_text()
        self.file.write_text(raw, encoding="utf-8-sig")
        report = self.summary()
        self.assertEqual(report["plan"]["workers"], 1)
        self.assertFalse(self.app.folder.exists())
        self.app.data.import_csv("orders", raw, key="id", schema=dict(id="text", branch="text", **SALES))
        stored = self.app.compute.summarize("orders", list(SALES), group_by="branch")
        for field in stored["results"]:
            self.assertEqual(field["groups"], report["results"][field["column"]])
        self.assertNotIn("engine.summarize_csv", self.app.catalog())

    @isolated_spawn_test
    def test_parallel_exact_large_stream(self):
        # Larger than the 2 MiB bulk import ceiling. Include UTF-8 and CRLF.
        with self.file.open("w", encoding="utf-8", newline="") as f:
            f.write("branch,sales,units,note\r\n")
            for i in range(8501):
                f.write('"Limpopo, SA",999999999999999.95,2,'+'é'*150+'\r\n')
            f.write('Gauteng,1,3,last')
        with patch.object(engine, "_resources", return_value=(4, 4000)):
            serial = self.summary(1)
            parallel = self.summary(2)
        self.assertGreater(parallel["blocks"], 4)
        self.assertTrue(parallel["worker_peaks_bytes"])
        self.assertEqual(parallel["results"], serial["results"])
        self.assertEqual(parallel["rows"], 8502)
        total = 99999999999999995 * 8501
        self.assertEqual(parallel["results"]["sales"][1]["total"], f"{total//100}.{total%100:02d}")

    def test_policy_and_adaptive_sample(self):
        for capacity,expected in [((2,5000),1),((4,800),1),((8,None),1),((8,2300),2),((8,4000),4)]:
            with patch.object(engine,"_resources",return_value=capacity):
                self.assertEqual(engine._plan(4, True)["workers"],expected)
                self.assertEqual(engine._plan("auto", False)["workers"],1)
        plan = {"workers":2,"max_pending":4}
        with patch.object(engine,"perf_counter",side_effect=[1,1.001]):
            self.assertEqual(list(engine._adaptive(len,iter(["A","BC"]),plan,"auto",3,len)),[1,2])
        self.assertEqual(plan["workers"],1)

    def test_single_pass_signed_and_quotes(self):
        self.file.write_bytes(b'key,n\n"a,b",-4\n"a,b",2')
        report = self.app.engine.summarize_csv(self.file, {"n":"int"})
        self.assertEqual(report["results"]["n"], [dict(group=None,count=2,total="-2",
                         minimum="-4", maximum="2", mean="-1.0000")])

    def test_validation(self):
        for bad in [b"", b"branch,units,sales,sales\nx,1,2,2", b"branch,sales,units\n",
                    b"branch,sales,units\nx,2.008,1", b'branch,sales,units\n"x\ny",1,2',
                    b"branch,sales,units\nx,5,-1",b"branch,sales,units\nx,5,1,2",
                    b"branch,sales,units\n\xff,3,4",b"branch,sales,units\nx,1,\0",
                    b"branch,sales,units\n"+b"x"*70000+b",1,2"]:
            self.file.write_bytes(bad)
            with self.assertRaises(ValueError):
                self.summary()
        self.file.write_text("branch,sales,units\nA,1,2")
        for invalid in [True, 0, 5, "4", None]:
            with self.assertRaises(ValueError):
                self.summary(invalid)

    def test_group_limit_across_blocks(self):
        self.file.write_text("branch,sales,units,notes\n"+"".join(
            f"{i},1,1,"+"x"*3000+"\n" for i in range(201)))
        with self.assertRaisesRegex(ValueError, "200 groups"):
            self.summary(1)

    @isolated_spawn_test
    def test_parallel_error_no_partial_result(self):
        self.file.write_text("branch,sales,units\n"+"A,2,1\n"*90000+"B,oops,2\n")
        with patch.object(engine, "_resources", return_value=(4, 4000)):
            with self.assertRaisesRegex(ValueError,"90002"):
                self.summary(2)
        self.file.unlink()

    def test_modified_input(self):
        self.file.write_text("branch,sales,units\nA,1,2\n")
        original = engine._partial
        def touch(task):
            with self.file.open("a") as f:
                f.write("B,3,4\n")
            return original(task)
        with patch.object(engine, "_partial", side_effect=touch):
            with self.assertRaisesRegex(ValueError,"changed"):
                self.summary(1)

    @isolated_spawn_test
    def test_embeddings_order_and_dedup(self):
        texts = ["machine fault", "sales", "sales"] * 55
        with patch.object(engine,"_resources",return_value=(4, 4000)):
            actual = list(self.app.engine.embed_stream(iter(texts),workers=2))
        self.assertEqual(actual,[self.app.rag.embed(t) for t in texts])
        actual[1]["values"].clear()
        self.assertTrue(actual[2]["values"])
        with self.assertRaises(ValueError):
            list(self.app.engine.embed_stream(["x"*8193]))

    @isolated_spawn_test
    def test_early_exit_and_bounded_prefetch(self):
        seen = []
        def stream():
            for i in range(10000):
                seen.append(i)
                yield "local data"
        with patch.object(engine,"_resources",return_value=(4,4000)):
            with closing(self.app.engine.embed_stream(stream(),workers=2)) as out:
                self.assertEqual(next(out),self.app.rag.embed("local data"))
        self.assertLessEqual(len(seen),257)

    def test_benchmark_and_report(self):
        with patch.object(engine,"_resources",return_value=(1,1024)):
            result = benchmark(200, 1)
        self.assertTrue(result["identical"])
        self.assertEqual(len(result["runs"]),3)
        self.assertIn("rows/s",_page(result))
        self.file.write_text("branch,sales,units\n<script>,1,1")
        self.assertIn("&lt;script&gt;",_page(self.summary()))
