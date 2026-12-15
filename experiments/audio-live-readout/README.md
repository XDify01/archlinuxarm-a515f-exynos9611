# Audio11: observe the inherited AUD clock path and VDD_INT

Audio09 r4 proved CPU-off ABOX SRAM, reserved DRAM and SysMMU staging.
Audio10 read the firmware's four AUD OPPs on-device, including its advertised
boot point of 1,180,000 kHz / 825,000 µV. The table does not show the current
ACPM gear, a voltage measurement, or permission to start the DSP.

Audio11 adds two deliberately invoked, root-only readouts to a separate
`-a51-arch-audlive-` kernel. The default build, r4 and Audio10 are unchanged.

- **Clock state:** reuses the existing PMU syscon, requires DISPAUD powered and
  the known ABOX CPU-off tuple, and takes two equal snapshots of the already
  exercised DISPAUD CMU fields. It temporarily reserves that CMU register
  aperture and refuses to read it if another driver owns it. No ABOX registers
  outside the PMU, TOP clock registers, IOMMU/IRQ/IPC, or clock/power writes.
  Reported Hz describe clock configuration, not a measured rate or proof that
  a gate carries a clock. If the bus selects the external TOP reference its
  rate is explicitly unknown. A guard checked between bounded reads cannot
  prevent every physical MMIO fault; keep the display awake, and stop if an
  unanticipated state, rate, or timeout appears.
- **Shared rail context, separately invoked:** reads only the S2MPU09 PMIC
  BUCK4 control and selector bytes twice using the proven PMIC read path
  (channel 2, PMIC bank type 1), with no regulator write. It refuses unverified
  channel geometry and stops on the first failure. Samsung calls BUCK4
  `vdd_int` and includes the external DISPAUD AUD reference in its VDD_INT
  VCLK. This **does not identify the DSP's live rail**. The selector value is
  not an electrical measurement, does not report the current AUD OPP, and
  must not be compared to the AUD table as a pass condition. Neither readout
  uses the failed CPU/GPU/AUD DVFS transport on ACPM channel 5.

## Build and boot only the optional diagnostic

From the clean builder checkout with pinned sources:

```sh
D=$PWD/experiments/audio-live-readout
bash "$D/build-audio-live.sh" "$PWD" --prepare-only
bash "$D/build-audio-live.sh" "$PWD"
```

The first command checks the exact prepared tree without requiring the usual
BOOT template or BusyBox. The second builds only kernel/modules and BOOT in
a separate worktree. Keep your prior BOOT and matching modules. Set `OUT`
to the printed `SUCCESS:` output and `PHONE` to your SSH target. Stage only
that release, before flashing:

```sh
bash "$D/install-modules.sh" "$OUT" "$PHONE"
```

Flash only the resulting `boot-arch-loopback.tar` in Odin AP. Do not erase,
repartition or rebuild the rootfs. Verify `uname -r` contains
`-a51-arch-audlive-`. Do not load the Audio09 modules while testing.

## Capture

On the phone, keep the display awake and use the existing debugfs mount.
Start with the clock-only capture, which sends no ACPM mailbox command:

```sh
sudo cat /sys/kernel/debug/acpm/a51_audio_clock_state > /tmp/audio11-clock-1.txt
sleep 1
sudo cat /sys/kernel/debug/acpm/a51_audio_clock_state > /tmp/audio11-clock-2.txt
```

Only if those captures show a stable `status=present`, optionally collect
the separate PMIC context:

```sh
sudo cat /sys/kernel/debug/acpm/a51_audio_vdd_int > /tmp/audio11-rail-1.txt
sleep 1
sudo cat /sys/kernel/debug/acpm/a51_audio_vdd_int > /tmp/audio11-rail-2.txt
```

Copy them back to the host under the experiment's ignored `output/`
directory. Check the clock report, adding the indicated optional arguments
only if both rail reports exist:

```sh
python3 "$D/check-audio-live.py" "$D/output/audio11-clock-1.txt" "$D/output/audio11-clock-2.txt"
# Optional: append --vdd-int "$D/output/audio11-rail-1.txt" "$D/output/audio11-rail-2.txt"
```

Exit 0 means the requested snapshots agree and were decoded. Exit 2 means
the device reported a blocker. Exit 1 means malformed or disagreeing
snapshots. None permits DSP startup. If the file is missing, confirm
diagnostic release/debugfs and stop rather than trying arbitrary registers.
If capture fails or the display/SSH behaves unexpectedly, revert to the
known-good BOOT and matching modules, and report the exact result.

## Source and remaining gate

Pinned Samsung vendor `23f87fb36310eee5e8ec5e27a3a0cd089209cbb4`:
`sound/soc/samsung/abox/abox.c` (CPU and power sequencing);
`drivers/soc/samsung/cal-if/exynos9610/{pmucal_local_exynos9610.h,cmucal-sfr.c,cmucal-node.c,cmucal-vclk.c}`
(DISP/AUD power guard, clock fields and parent order);
`arch/arm64/boot/dts/samsung/exynos9611-a51_common.dtsi` (BUCK4 name);
`include/linux/mfd/samsung/s2mpu09-regulator.h` and
`drivers/regulator/s2mpu09-regulator.c` (BUCK4 selector conversion).

The actual per-gear supply ownership and live AUD gear/rail remain unknown.
Before activating the DSP, establish verified runtime ACPM transport or
another authoritative gear readback, the physical rail and its safe
transition/rollback, and vendor DRAM/retention, GIC and IPC handling.

## Host fixtures

```sh
python3 "$D/tests/test-decode.py"
python3 "$D/tests/test-check.py"
```
