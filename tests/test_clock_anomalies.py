import unittest
from unittest.mock import patch

from salt_concurrent import ProgressWatch
from salt_errors import ExecutionError


class ClockTests(unittest.TestCase):
    def setUp(self):
        with patch("time.monotonic", return_value=0), patch("time.time", return_value=100):
            self.watch = ProgressWatch(0, 10)

    def check(self, seconds, drift, count=0):
        with patch("time.monotonic", return_value=seconds), patch("time.time", return_value=100+seconds+drift):
            self.watch.check(count)

    def test_forward(self):
        with self.assertRaisesRegex(ExecutionError, "clock"):
            self.check(1, 5)

    def test_backward(self):
        with self.assertRaisesRegex(ExecutionError, "clock"):
            self.check(1, -5)

    def test_progress_extends_window(self):
        self.check(9, 0, 1)
        self.check(18, 0, 2)

    def test_stall(self):
        with self.assertRaisesRegex(ExecutionError, "progress"):
            self.check(11, 0)

    def test_small_drift_tolerated(self):
        self.check(2, .01)
