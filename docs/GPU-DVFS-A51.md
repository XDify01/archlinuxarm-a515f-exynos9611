# Galaxy A51: G3D firmware DVFS verification

This is opt-in pending hardware validation; standard builds keep the original
Panfrost clock and power-domain path. On this board an unresponsive ACPM DVFS
channel has already been observed with CPU requests. G3D DVFS deliberately does
not use the CPU's AP PLL workaround or write GPU voltage itself.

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

The driver first compares a read-only ACPM frequency reply with the locked PLL
and requires a board OPP match. Failed preflight means no frequency command is
issued. A posted command alone is not proof of change: a transition also requires
the physical clock to settle at the requested frequency. On a failed transition,
further requests are latched off for that boot. The power-domain lock serializes
CMU observations with power transitions. Governor polling doesn't itself extend
runtime autosuspend. No full system suspend is implied.

With DVFS enabled, a GPU probe that runs before the ACPM provider binds is
retried by the driver core. No firmware frequency query is sent while waiting.
The standard A51 kernel uses the driver's normal deferred-probe timeout
(10 seconds by default with modules enabled, after the late initcall). If the
provider is still missing at timeout, or explicitly disabled in the DT, Panfrost
continues with the boot clock and no devfreq device. Do not disable the timeout
with `deferred_probe_timeout=-1` when testing a missing provider.

## Build and boot

1. Build normally first without opting in. Confirm the same working Panfrost
   desktop and verify `cat /sys/module/exynos9610_g3d_pd/parameters/acpm_dvfs`
   prints `N`.
2. Keep that known-good BOOT and its matching modules for rollback. In a
   **separate test builder checkout/worktree**, add or enable the following
   in `configs/kernel-a51.config`, then run the standard kernel and BOOT
   builder steps for the mode you use:
   ```text
   CONFIG_EXYNOS9610_G3D_ACPM_DVFS=y
   ```
   This preserves the existing command line, rootfs, UniLoader configuration
   and BOOT template. If your boot setup already lets you append arguments
   safely, the equivalent built-in driver parameter is
   `exynos9610_g3d_pd.acpm_dvfs=1`; do not force or replace the current command
   line. Do not use recovery or system suspend to test this.
3. Boot the matching test bundle once. Check:
   ```sh
   uname -r
   cat /sys/module/exynos9610_g3d_pd/parameters/acpm_dvfs
   sudo dmesg | grep -Ei 'G3D ACPM|G3D DVFS|panfrost|acpm.*timeout|deferred probe'
   ls -d /sys/class/devfreq/*11500000.gpu*
   ```
   If the GPU starts before ACPM, there may be no devfreq device until reprobe.
   With the standard timeout, allow 10 seconds after early boot before
   judging a missing node, and check `/sys/kernel/debug/devices_deferred` if
   debugfs is mounted. A pending `waiting for the G3D ACPM provider` line is
   not the old terminal `G3D DVFS unavailable (-517)` result.

   Once ACPM has bound, a `G3D ACPM DVFS verified` line and a GPU devfreq
   device are the prerequisites for the rate tests below. If the opt-in
   prints `Y` but there is no GPU devfreq node and dmesg says
   `G3D DVFS unavailable` with a different error (for example, ACPM readback
   timed out) or reports no matching board OPP, stop there. Verify that the
   accelerated desktop works at the boot clock and provide the dmesg lines.
   An actual firmware readback failure is distinct from probe ordering.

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
