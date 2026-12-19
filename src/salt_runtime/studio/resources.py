"""System-wide resource counters. Missing readings remain unknown."""
from pathlib import Path
import sys
import threading
import time


def counters():
    if sys.platform == "linux":
        with open("/proc/stat", encoding="ascii") as stream:
            ticks = list(map(int, stream.readline().split()[1:9]))
        memory = {}
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            key, value = line.split(":", 1)
            if key in ("MemTotal", "MemAvailable"):
                memory[key] = int(value.split()[0])*1024
        return sum(ticks), sum(ticks[3:5]), memory["MemTotal"], memory["MemAvailable"]
    if sys.platform == "win32":
        import ctypes as c

        class Memory(c.Structure):
            _fields_ = [("length", c.c_uint32), ("load", c.c_uint32),
                        ("physical_and_virtual", c.c_uint64 * 7)]

        kernel = c.windll.kernel32
        idle, system, user = c.c_uint64(), c.c_uint64(), c.c_uint64()
        memory = Memory(c.sizeof(Memory))
        if not kernel.GetSystemTimes(c.byref(idle), c.byref(system), c.byref(user)):
            raise c.WinError()
        if not kernel.GlobalMemoryStatusEx(c.byref(memory)):
            raise c.WinError()
        return system.value + user.value, idle.value, *memory.physical_and_virtual[:2]
    raise OSError("unsupported platform")


class Monitor:
    def __init__(self):
        self.previous = None
        self.lock = threading.Lock()
        self.last = float("-inf")
        self.sample = {}

    def read(self):
        with self.lock:
            now = time.monotonic()
            if now - self.last < .25:
                return self.sample
            self.last = now
            cpu = ram = None
            try:
                total, idle, size, available = counters()
                if size > 0 and 0 <= available <= size:
                    ram = round(100*(size-available)/size, 1)
                if self.previous:
                    ticks, rest = total-self.previous[0], idle-self.previous[1]
                    if ticks > 0 and 0 <= rest <= ticks:
                        cpu = round(100*(ticks-rest)/ticks, 1)
                self.previous = total, idle
            except (OSError, ValueError, KeyError, IndexError):
                self.previous = None
            self.sample = dict(cpu=cpu, ram=ram)
            return self.sample
