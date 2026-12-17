"""Validation of the v0.4.3 heartbeat A/B benchmark."""
import unittest

from benchmark_heartbeat import benchmark


class HeartbeatBenchmarkTests(unittest.TestCase):
    def test_comparison_reports_both_modes(self):
        report = benchmark(size=6, repetitions=1, workers=2,
                           batch_size=3, lease_seconds=2,
                           work_delay=0.02, heartbeat_interval=0.1)
        self.assertEqual(set(report["modes"]), {"off", "on"})
        for mode in ("off", "on"):
            result = report["modes"][mode]
            self.assertEqual(result["successful_runs"], 1)
            self.assertEqual(result["failed_runs"], 0)
            self.assertEqual(result["runs"][0]["completed"], 6)
            self.assertEqual(result["runs"][0]["replay_attempts"], 0)

    def test_invalid_parameters(self):
        with self.assertRaises(ValueError):
            benchmark(heartbeat_interval=1, lease_seconds=1)
        with self.assertRaises(ValueError):
            benchmark(repetitions=0)


if __name__ == "__main__":
    unittest.main()
