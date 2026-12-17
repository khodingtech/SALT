"""Regression checks for the v0.3 benchmark harness."""
import unittest

from benchmark import benchmark, measure, transform


class BenchmarkTests(unittest.TestCase):
    def test_transform(self):
        self.assertEqual(transform("uppercase", "salt"), "SALT")
        self.assertEqual(
            transform("sha256", "salt"),
            __import__("hashlib").sha256(b"salt").hexdigest(),
        )

    def test_measure(self):
        result, seconds, peak = measure(lambda: [1, 2, 3])
        self.assertEqual(result, [1, 2, 3])
        self.assertGreaterEqual(seconds, 0)
        self.assertGreaterEqual(peak, 0)

    def test_benchmark_checks_results_and_resume(self):
        results = benchmark(5, "sha256", 2)
        self.assertEqual(set(results).intersection({"baseline", "salt_fresh", "salt_resume"}),
                         {"baseline", "salt_fresh", "salt_resume"})
        self.assertGreater(results["salt_fresh"]["median_seconds"], 0)


if __name__ == "__main__":
    unittest.main()
