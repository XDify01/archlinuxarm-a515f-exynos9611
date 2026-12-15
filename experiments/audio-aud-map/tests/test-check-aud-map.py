#!/usr/bin/env python3
"""Exercise the report checker through its real CLI with synthetic files."""
from pathlib import Path
import subprocess
import sys
import tempfile

tool = Path(__file__).resolve().parents[1] / "check-aud-map.py"
sample = ("a51-aud-fvmap-v1\nstatus=present\ndomain=8\nlevels=2\n"
          "type_raw=7\ninit_level_raw=1\nvendor_boot_khz=1180000\n"
          "opp 1180000 925000\nopp 394000 650000\n")
no_plugin = "a51-aud-fvmap-v1\nstatus=no-attached-dvfs-plugin\n"
with tempfile.TemporaryDirectory() as directory:
    a, b = (Path(directory) / name for name in ("one.txt", "two.txt"))
    def check(first, second, code, text):
        a.write_text(first)
        b.write_text(second)
        result = subprocess.run([sys.executable, tool, a, b], check=False,
                                capture_output=True, text=True)
        assert result.returncode == code, result
        assert text in (result.stdout + result.stderr), result
    check(sample, sample, 0, "1180000 kHz / 925000 µV")
    absent = sample.replace("opp 1180000", "opp 590000")
    check(absent, absent, 2, "not in the reported AUD table")
    check(no_plugin, no_plugin, 2, "No attached")
    check(sample, absent, 1, "snapshots disagree")
    dup = sample + "opp 1180000 935000\n"
    check(dup, dup, 1, "duplicate OPP")
    bad = sample.replace("levels=2", "levels=32")
    check(bad, bad, 1, "inconsistent OPP count")
    check("not an AUD report", sample, 1, "not an A51 AUD snapshot")
    check(sample*100, sample*100, 1, "capture is too large")
print("AUD checker: eight CLI scenarios passed")
