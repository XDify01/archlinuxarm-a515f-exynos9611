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

    def test_defaults_all_supported_cores(self):
        from shutil import copytree

        self.state(1, "disable", 1)
        self.state(1, "default_status", "disabled")
        self.write("online", "0-7")
        for cpu in (0, 2, 3):
            copytree(self.root / "cpu1", self.root / f"cpu{cpu}")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            SAMPLER["check_defaults"](self.root)
        self.assertIn("Four A51 Cortex-A53 cores", out.getvalue())
        self.assertEqual([line.split()[0] for line in out.getvalue().splitlines()[2:]],
                         ["cpu0", "cpu1", "cpu2", "cpu3"])
        self.state(1, "disable", 0)
        with self.assertRaisesRegex(ValueError, "idle states do not match"):
            SAMPLER["check_defaults"](self.root)
        self.state(1, "disable", 1)
        self.state(1, "default_status", "enabled")
        with self.assertRaisesRegex(ValueError, "not disabled by default"):
            SAMPLER["check_defaults"](self.root)
        (self.root / "cpu2/cpuidle/driver/name").unlink()
        self.state(1, "default_status", "disabled")
        with self.assertRaisesRegex(ValueError, "found 3"):
            SAMPLER["check_defaults"](self.root)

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


class BatteryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        values = {"battery/status": "Discharging", "battery/voltage_now": 4_000_000,
                  "battery/current_now": -180_000, "battery/temp": 275,
                  "sm5713-charger/online": 0}
        for file, value in values.items():
            path = self.root / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"{value}\n")

    def test_signed_units_and_integration(self):
        report = SAMPLER["battery_summary"]
        with patch("time.monotonic", return_value=12.0):
            sample = SAMPLER["battery_read"](self.root)
        self.assertEqual(sample, (12.0, 180.0, 720.0, 275))
        # Unequal timestamps and power prove elapsed weighting.
        text = report([sample, (14, 180, 720, 282), (19, 360, 1440, 270)])
        self.assertIn("0.47 mAh, 1.90 mWh", text)
        self.assertIn("977.1 mW", text)
        self.assertIn("27.0–28.2 °C", text)

    def test_rejects_online_charging_and_unavailable(self):
        read = SAMPLER["battery_read"]
        cases = (("sm5713-charger/online", "1"), ("battery/status", "Charging"),
                 ("battery/current_now", "0"), ("battery/current_now", "180000"),
                 ("battery/voltage_now", "0"), ("battery/temp", "bad"))
        for rel, val in cases:
            with self.subTest(field=rel, value=val):
                path = self.root / rel
                old = path.read_text()
                path.write_text(val)
                with self.assertRaises(ValueError):
                    read(self.root)
                path.write_text(old)
        (self.root / "battery/current_now").unlink()
        with self.assertRaises(OSError):
            read(self.root)

    def test_long_gap_is_invalid(self):
        with self.assertRaisesRegex(ValueError, "sample gap"):
            SAMPLER["battery_summary"]([(0, 180, 720, 275), (11, 180, 720, 270)])

    def test_bad_midwindow_read_keeps_cpu_window_without_estimate(self):
        sample = SAMPLER["sample_battery"]
        from unittest.mock import Mock

        read = Mock(side_effect=[(0, 180, 720, 275), ValueError("charger online")])
        with patch("time.monotonic", side_effect=[0, 0, 5, 6]), \
             patch("time.sleep") as sleep, \
             patch.dict(sample.__globals__, {"battery_read": read}):
            message, failed = sample(self.root, 60)
        self.assertTrue(failed)
        self.assertIn("unavailable: charger online", message)
        self.assertEqual(sleep.call_args.args, (54,))


if __name__ == "__main__":
    unittest.main()
