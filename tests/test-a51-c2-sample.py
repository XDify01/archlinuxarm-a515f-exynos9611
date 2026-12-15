#!/usr/bin/env python3
"""Host fixtures for the read-only A51 C2 sampler."""
import contextlib
import io
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "a51-c2-sample.py"
SAMPLER = runpy.run_path(str(SCRIPT))
MAIN = SAMPLER["main"]


class SampleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.write("cpu1/cpuidle/driver/name", "a51_core_idle")
        self.write("online", "0-3,5-7")
        for state, name in enumerate(("WFI", "C2")):
            self.state(state, "name", name)
            self.state(state, "disable", state)
            for field in SAMPLER["COUNTERS"]:
                self.state(state, field, 100)

    def write(self, name, value):
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f"{value}\n", encoding="ascii")

    def state(self, state, field, value):
        self.write(f"cpu1/cpuidle/state{state}/{field}", value)

    def test_matched_stats(self):
        self.state(1, "disable", 0)
        out = io.StringIO()

        def fake_sleep(seconds):
            self.assertEqual(seconds, 2)
            self.state(0, "usage", 110)
            self.state(0, "time", 300100)
            self.state(1, "usage", 106)
            self.state(1, "rejected", 104)
            self.state(1, "time", 400100)

        with patch.object(sys, "argv", [str(SCRIPT), "--cpu", "1", "--seconds", "2",
                                        "--expect", "enabled"]), \
             patch.dict(MAIN.__globals__, {"SYS_CPU": self.root}), \
             patch("time.sleep", side_effect=fake_sleep), \
             patch("time.monotonic_ns", side_effect=[0, 2_000_000_000]), \
             contextlib.redirect_stdout(out):
            MAIN()
        lines = out.getvalue().splitlines()
        self.assertIn("elapsed 2.000 s", lines[0])
        self.assertEqual(lines[2].split(), ["WFI", "10", "0", "300000", "5.0", "0.0", "0.0", "15.0"])
        self.assertEqual(lines[3].split(), ["C2", "6", "4", "400000", "3.0", "2.0", "40.0", "20.0"])
        self.assertEqual((self.root / "cpu1/cpuidle/state1/disable").read_text(), "0\n")

    def test_wrong_state_or_offline(self):
        snap = SAMPLER["snapshot"]
        with self.assertRaisesRegex(ValueError, "idle states do not match"):
            snap(self.root, 1, 0)
        with self.assertRaisesRegex(ValueError, "offline"):
            snap(self.root, 4, 1)

    def test_invalid_interval(self):
        snap = SAMPLER["snapshot"]
        diff = SAMPLER["delta"]
        before = snap(self.root, 1, 1)
        self.state(1, "time", 0)
        with self.assertRaisesRegex(ValueError, "counters reset"):
            diff(before, snap(self.root, 1, 1))
        self.write("online", "0-2,5-7")
        with self.assertRaisesRegex(ValueError, "online CPUs changed"):
            diff(before, snap(self.root, 1, 1))


if __name__ == "__main__":
    unittest.main()
