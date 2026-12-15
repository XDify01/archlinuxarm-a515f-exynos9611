# Galaxy A51: G3D firmware DVFS verification

Standard Galaxy A51 builds use the fixed GPU boot clock while the
boot regression is being investigated. The channel-0 DVFS backend remains
compiled; it can be tested later in the same kernel with a different boot
argument. Frequency scaling remains hardware-unverified. G3D DVFS does not
use the CPU's AP PLL workaround or write GPU voltage itself.

## Source and mechanism

The pinned Samsung vendor tree (23f87fb36310eee5e8ec5e27a3a0cd089209cbb4) supplies:

- `arch/arm64/boot/dts/exynos/exynos9610.dts`: Mali G3D ACPM domain, channel
  handshake and the 11 stock frequency points (260 to 1053 MHz).
- `arch/arm64/boot/dts/samsung/exynos9611-a51_common.dtsi`: G3D supply is
  S2MPU09 BUCK5, not an LDO.
- `drivers/gpu/arm/tHEx/r10p0/platform/exynos/gpu_exynos9610.c` and
  `drivers/soc/samsung/cal-if/{acpm_dvfs.c,acpm_dvfs.h,cal-if.c}`: ACPM domain 4
  accepts rates in kHz and manages both the frequency and voltage. The Linux
  OPP entries accordingly describe frequencies only, not a guessed ASV table.
- `drivers/soc/samsung/cal-if/exynos9610/cmucal-{node,sfr}.c`: PLL divisors,
  lock, enable and BUSD mux needed for independent physical clock readback.
- `include/linux/mfd/samsung/s2mpu09-regulator.h` and
  `drivers/regulator/s2mpu09-regulator.c`: BUCK5 B5OUT is register 0x21,
  300000 µV + selector × 6250 µV. The new diagnostic reports that programmed
  selector through the existing read-only ACPM PMIC operation, not electrical
  measurements.

The driver first checks the AP-visible command queue on channel 0, the
attached DVFS plugin, and the G3D frequency/voltage map. It reads only aligned words in
the known AP-readable SRAM windows and takes two matching map snapshots. No
mailbox command is sent if the descriptor or map is unsupported, malformed,
missing, unstable, or does not contain the current PLL rate. This uses the
vendor's `ipc_ap_max` and plugin layout (`acpm/fw_header/{framework.h,common.h}`),
and the 24-byte map header array for G3D domain index 4 (`cal-if/fvmap.{c,h}`).
It does not read or load plugin code.

Passing the metadata checks does not establish that firmware answers on
the command queue. The driver sends one read-only frequency query through
the shared ACPM queue, with no retries or alternate doorbell/index mode. Its reply still has to match
the locked PLL and a board OPP. A posted command is not proof of a transition:
at runtime the physical clock has to settle at the requested rate. A failed
transition latches off further requests. The power-domain lock serializes CMU
reads with power transitions; governor polling doesn't extend runtime
autosuspend. No full system suspend is implied.

Earlier boots incorrectly sent requests on channel 5. In the pinned
vendor source, `clk-exynos9610.c` passes the clock-controller node to
`cal_if_init()`; `cal-if.c` supplies it to `exynos_acpm_set_device()`; and
`cal-if/acpm_dvfs.c` requests its `acpm-ipc-channel=<0>` for DVFS commands.
The separate `acpm_dvfs` node at channel 5 registers only its MIF QoS
notification callback. The observed channel 5 owner 4 and single-slot
descriptor do not qualify it as a DVFS command channel. A previous timeout
on channel 5 is not evidence that channel 0 is unresponsive. The existing
Linux `exynos-acpm-dvfs` module may still bind the legacy channel 5 child
and print its banner. Probe only registers diagnostic files; it sends no
frequency request. Do not read its `dump` or write its `set` debugfs file
during this test: those manual paths still issue legacy channel 5 requests.
Normal CPU frequency control stays on its AP clock/PMIC path.

Channel 0 was observed as a 15-slot, 16-byte, polled queue. The driver still
requires a live descriptor owned by the DVFS plugin, matching the expected
mailbox bit and polled queue layout, before using it. Shared ACPM queue
arbitration and sequence handling are unchanged. The new route is
source-supported but has not yet been boot-verified.

With DVFS enabled, a GPU probe that runs before the ACPM provider binds is
retried by the driver core. No firmware frequency query is sent while waiting.
The standard A51 kernel uses the driver's normal deferred-probe timeout
(10 seconds by default with modules enabled, after the late initcall). If the
provider is still missing at timeout, or explicitly disabled in the DT, Panfrost
continues with the boot clock and no devfreq device. Do not disable the timeout
with `deferred_probe_timeout=-1` when testing a missing provider.

## Build and boot

1. Keep your working BOOT and matching modules for rollback. On the first
   ordinary boot, leave GPU DVFS off. Verify working graphics and that
   `cat /sys/module/exynos9610_g3d_pd/parameters/acpm_dvfs` prints `N`.
   No GPU devfreq device is expected in that case.
2. Only after the ordinary boot is stable, a separate attended GPU test can
   use the same kernel and modules with
   `exynos9610_g3d_pd.acpm_dvfs=1` appended to the existing kernel bootargs.
   Do not also enable C2 during that first comparison. Do not live-rebind
   Panfrost on an active display, use recovery, or trigger system suspend.
   Confirm the argument took effect and collect:
   ```sh
   uname -r
   cat /sys/module/exynos9610_g3d_pd/parameters/acpm_dvfs
   sudo dmesg | grep -Ei 'G3D ACPM|G3D DVFS|panfrost|acpm.*timeout|deferred probe|ch0'
   ls -d /sys/class/devfreq/*11500000.gpu*
   ```
   `Y` means the driver attempts the checks, not that DVFS is active.
   If the GPU starts before ACPM, there may be no devfreq device until reprobe.
   With the standard timeout, allow 10 seconds after early boot before
   judging a missing node, and check `/sys/kernel/debug/devices_deferred` if
   debugfs is mounted. A pending `waiting for the G3D ACPM provider` line is
   not the old terminal `G3D DVFS unavailable (-517)` result.

   Read the `G3D ACPM preflight` lines together with any later Panfrost
   result:

   - **`no query`:** the metadata check refused to send anything to channel
     0. Save the lines, verify the desktop renders at the boot clock, and
     stop. Do not write to the ACPM debugfs command interfaces.
   - **`checking one firmware reply`, then `unavailable (-62)`:** the
     metadata was consistent, but there is still no confirmed firmware
     reply. Save the channel 0 descriptor and timeout lines and stop with
     fixed graphics. Do not try a raw doorbell, change queue indices, or
     retry the command manually. If your existing boot setup lets you add
     an argument, `exynos_acpm.dump_chan=0` can capture full command slots;
     this is optional and does not enable requests.
   - **`G3D ACPM DVFS verified` plus a GPU devfreq node:** firmware and PLL
     readback agreed and a board OPP matched. Only then do the rate checks
     below.

## Disable for one boot

If your boot setup lets you append arguments, add
`exynos9610_g3d_pd.acpm_dvfs=0` to the existing kernel command line. Do not
replace or force the full command line. This skips the G3D checks and uses the
original fixed clock. Verify that the module parameter prints `N`. The standard build already defaults to this fixed-clock path.

## Confirm real transitions

Use an existing accelerated Wayland application or GPU workload under the
desktop session. Run these commands in a root shell only after preflight passes.
Do not force runtime power or use the driver's manual power/SMC debugfs knobs.

```sh
d=/sys/class/devfreq/11500000.gpu
cat "$d"/{governor,available_frequencies,cur_freq}
oldmin=$(cat "$d/min_freq")
oldmax=$(cat "$d/max_freq")
trap 'echo 0 > "$d/min_freq"; echo "$oldmax" > "$d/max_freq"; echo "$oldmin" > "$d/min_freq"' EXIT

echo 0 > "$d/min_freq"
echo 338000000 > "$d/max_freq"
echo 338000000 > "$d/min_freq"
sleep 2
cat "$d/cur_freq" "$d/device/g3d_selector_microvolts"
grep -E 'domain:|G3D_PLL_RATE' /sys/kernel/debug/exynos9610-g3d/dump

echo 572000000 > "$d/max_freq"
echo 572000000 > "$d/min_freq"
sleep 2
cat "$d/cur_freq" "$d/device/g3d_selector_microvolts"
grep -E 'domain:|G3D_PLL_RATE' /sys/kernel/debug/exynos9610-g3d/dump
cat "$d/trans_stat"
```

If the GPU runtime-suspended and its PLL is unreadable, capture the sample with
an active application rendering; do not interpret zero as a valid clock.
Exit the shell to restore the saved governor bounds; then run a brief
load/idle/load cycle and confirm rendering stays stable, runtime power
can return to idle, and the kernel did not log a PLL/GPU reset, hang, SError,
new ACPM timeout or an unconfirmed-transition message. Stop on instability
or unusual temperature rise instead of stressing a fault.

**Pass for frequency:** two distinct rates in sysfs and physical PLL readback
at the selected points (within 1 MHz), then normal automatic transitions.
**Voltage evidence:** capture both BUCK5 selector readings. Different stable
settings are evidence of firmware-managed voltage changes; identical readings
can reflect shared ASV voltages and do not by themselves prove or disprove
voltage scaling. **Fail:** a reported frequency change without matching PLL
readback, display corruption/reset, failure to idle, or the backend latching
off after a transition. Reboot the known-good build if needed; keep logs and
specify which image and kernel release were used.
