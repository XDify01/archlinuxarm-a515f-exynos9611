#!/usr/bin/env python3
"""Exercise the real Audio11 CLI against synthetic, bounded reports."""
from pathlib import Path
import subprocess
import sys
import tempfile

tool = Path(__file__).resolve().parents[1] / "check-audio-live.py"
clock = (
    "a51-audio-clock-v1\ndispaud=0x0003000f\ncpu_request=0x00000001\n"
    "cpu_status=0x10010000\ncpu_option=0x00000000\npll=0xa02d0110\n"
    "pll_k=0x00005eff\naudif_div=0x00000017\nbus_div=0x00000002\n"
    "bus_mux=0x00000000\nref_user=0x00000010\npll_out_hz=1179648040\n"
    "audif_config_hz=49152001\nbus_config_hz=393216013\n"
    "bus_parent=aud-pll-divider\nstatus=present\n"
)
rail = "a51-audio-vdd-int-v1\nstatus=present\nb4ctrl=0x80\nb4out=0x54\nmode=2\nselector_uv=825000\n"
blocked = "a51-audio-clock-v1\nstatus=power-guard-rejected\n"
timeout = "a51-audio-vdd-int-v1\nstatus=pmic-read-failed\nerror=-62\n"
with tempfile.TemporaryDirectory() as directory:
    paths = tuple(Path(directory) / str(i) for i in range(4))

    def check(first, second, code, text, rails=None):
        for path, fixture in zip(paths, (first, second) + (rails or ())):
            path.write_text(fixture)
        args = [sys.executable, tool, *paths[:2]]
        if rails:
            args += ["--vdd-int", *paths[2:]]
        result = subprocess.run(args, check=False, capture_output=True, text=True)
        assert result.returncode == code, result
        assert text in (result.stdout + result.stderr), result

    check(clock, clock, 0, "393216013 Hz via aud-pll-divider")
    check(clock, clock, 0, "not a voltage measurement", (rail, rail))
    check(clock, clock, 2, "pmic-read-failed", (timeout, timeout))
    check(clock, clock, 1, "rail snapshots disagree", (rail, timeout))
    bad = rail.replace("825000", "830000")
    check(clock, clock, 1, "inconsistent VDD_INT", (bad, bad))
    check(clock, blocked, 1, "clock snapshots disagree")
    check(blocked, blocked, 2, "power-guard-rejected")
    bad = clock.replace("cpu_status=0x10010000", "cpu_status=0x10010001")
    check(bad, bad, 1, "inconsistent clock")
    top = clock.replace("393216013", "0").replace("aud-pll-divider", "top-aud-reference-not-read")
    check(top, top, 0, "its rate was not read")
    check(clock * 30, clock * 30, 1, "snapshot too large")
print("Audio11 checker: 10 CLI scenarios passed")
