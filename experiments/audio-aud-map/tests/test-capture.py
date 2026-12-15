#!/usr/bin/env python3
"""Run exact kernel capture code on synthetic read-only aligned SRAM fixtures."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

here = Path(__file__).resolve().parent
patch = (here.parent / "01-a51-aud-fvmap-readout.patch").read_text()
added = "\n".join(line[1:] for line in patch.splitlines()
                  if line.startswith("+") and not line.startswith("+++"))
start = added.index("#define A51_AUD_SRAM_START")
stop = added.index("static int a51_aud_fvmap_show", start)
with tempfile.TemporaryDirectory() as directory:
    temp = Path(directory)
    (temp / "capture-under-test.h").write_text(added[start:stop])
    cc = shlex.split(os.environ.get("HOSTCC", "cc"))
    binary = temp / "test-capture"
    subprocess.run([*cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-I", temp, here / "test_capture_fixture.c", "-o", binary],
                   check=True)
    subprocess.run([binary], check=True)
