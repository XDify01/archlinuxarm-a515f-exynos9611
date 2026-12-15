# A51 Audio10: read the firmware's AUD operating-point table

Audio09 r4 already demonstrated RT5665 identification and CPU-off ABOX SRAM,
reserved DRAM and SysMMU staging on the SM-A515F EUR OPEN REV01. It did not
run the DSP. The next gate is whether the firmware exposes the AUD operating
point that Samsung's ABOX boot sequence requests. The previously observed
1.179648 GHz inherited PLL is not evidence of an ACPM gear or its voltage.

This experiment adds a separate, root-only debugfs file to the existing ACPM
driver in an isolated BOOT build. The file reads only bounded, aligned words
from the driver's existing mapped ACPM SRAM, only when explicitly read. It
does not send messages to ACPM, configure clocks, change PMIC state, enable
ABOX, copy or execute firmware, touch codec/amp, add an ALSA card, or reserve
the r4 memory region. Normal builder and r4 files are unchanged.

The source layout is from pinned Samsung vendor
`23f87fb36310eee5e8ec5e27a3a0cd089209cbb4`:
`drivers/soc/samsung/acpm/acpm.c` (DVFS plugin attachment and window),
`drivers/soc/samsung/cal-if/{fvmap.h,fvmap.c,exynos9610/acpm_dvfs_exynos9610.h}`
(24-byte headers in an array, AUD index 8, map-relative rate/voltage
offset), the Exynos9610 DTS (`fvmap_offset = 0x6000`, max gear
`1180000` kHz), and `sound/soc/samsung/abox/abox.c:abox_enable()`
(max gear requested before DSP boot). The 8 KiB map cap and attached,
persistent DVFS check follow the vendor sources. No arbitrary address
parameters, broader firmware dumps, or new firmware are involved.

## Build the isolated readout

From the existing clean builder repository with pinned source checkouts:

```sh
D=$PWD/experiments/audio-aud-map
bash "$D/build-aud-map.sh" "$PWD" --prepare-only
bash "$D/build-aud-map.sh" "$PWD"
```

Prepare-only checks exact patch composition in a fresh worktree; it does not
require a BOOT template or BusyBox, and does not compile or package. The full
build requires the usual builder toolchain and inputs. It produces a unique
`-a51-arch-audmap-` release and reports its `SUCCESS:` output directory.
No rootfs rebuild or flash is performed by the script.

Keep the known-good BOOT archive and matching modules. Set `OUT` to the
successful build's output directory and `PHONE` to your SSH target. Stage only
the new release while still running the known-good kernel:

```sh
bash "$D/install-modules.sh" "$OUT" "$PHONE"
```

Flash only that output's `boot-arch-loopback.tar` in Odin AP as in the existing
builder runbook. Do not erase userdata or alter partitions. Reboot and confirm
the new `uname -r` suffix. Do **not** load the Audio09 modules for this test.

## Capture and interpret

In the phone's shell, while booted into the diagnostic build, collect two
independent snapshots (no boot test, firmware upload, or device configuration).
On the baseline diagnostic kernels debugfs should already be mounted:

```sh
uname -r
sudo cat /sys/kernel/debug/acpm/a51_aud_fvmap > /tmp/a51-aud-map-1.txt
sleep 1
sudo cat /sys/kernel/debug/acpm/a51_aud_fvmap > /tmp/a51-aud-map-2.txt
```

Copy only those two text files to the experiment's ignored output directory
on the build host and run:

```sh
mkdir -p "$D/output"
scp "$PHONE:/tmp/a51-aud-map-1.txt" "$PHONE:/tmp/a51-aud-map-2.txt" "$D/output/"
python3 "$D/check-aud-map.py" "$D/output/a51-aud-map-1.txt" "$D/output/a51-aud-map-2.txt"
```

- **Exit 0:** identical bounded captures advertise `1180000` kHz and a numeric
  voltage in µV. This only qualifies the table gate. It does not prove that
  the current gear or rail matches it, that an ACPM transition works, or
  that the DSP can execute safely.
- **Exit 2:** consistent captures show a missing/detached plugin, absent
  AUD data, different layout, unstable firmware snapshot, or no exact
  boot OPP. Return the two outputs; do not substitute a PLL rate, a nearby
  OPP, or a PMIC write.
- **Exit 1:** malformed or disagreeing samples. Return both outputs and the
  `uname -r` result. If the file is missing, confirm the diagnostic suffix
  and existing debugfs mount, then report the result rather than reading
  arbitrary physical memory.

The diagnostic does not persist a hardware state. Reflash the prior known-good
BOOT to return to that exact release. A future DSP experiment still needs
working read-only live ACPM gear evidence, a verified rail/clock transition
and rollback, DRAM request and pad-retention handling, and GIC/IPC lifecycle
before ever asserting the DSP CPU power or execution bits.

## Host checks

```sh
python3 "$D/tests/test-capture.py"
python3 "$D/tests/test-check-aud-map.py"
```

The first runs the kernel patch's actual capture logic with synthetic SRAM,
checking disallowed ranges and malformed descriptors without touching
hardware. The second exercises the real checker CLI.
