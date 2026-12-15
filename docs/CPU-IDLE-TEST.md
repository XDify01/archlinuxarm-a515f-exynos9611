# Galaxy A51: experimental Cortex-A53 C2

The driver initially leaves C2 disabled on each Cortex-A53. WFI remains available.
The Cortex-A73 cluster uses the existing architectural WFI path. No cluster
collapse, system idle, ACPM handshakes, or suspend/resume are enabled. This is
an incremental part of roadmap #14, not qualification of all power states.

Vendor reference is the pinned Exynos9611 mirror at
`23f87fb36310eee5e8ec5e27a3a0cd089209cbb4`:
`arch/arm64/boot/dts/exynos/exynos9610.dts` (CL0 C2 PSCI parameter
0x00010000, 35/90 us entry/exit, 750 us residency);
`drivers/cpuidle/cpuidle-exynos64.c` and
`drivers/soc/samsung/exynos-cpupm.c` (ordering around PSCI);
`drivers/soc/samsung/cal-if/exynos9610/pmucal_cpu_exynos9610.h`
(CL0 register 0x2000 + 0x80 * MPIDR.Aff0, low nibble).
A73 has additional shared sequencer and SHORTSTOP operations; cluster/system
states add last-man/idle-IP and ACPM coordination. These are outside this patch.

## Device test (manual; no persistence)

1. Keep the previously working BOOT and its matching modules for recovery.
   Build the normal loopback kernel/BOOT via the usual builder, install its
   matching modules, and boot without enabling anything. Record `uname -r`,
   `cat /sys/devices/system/cpu/online`, and the boot and power-supply logs.
   Confirm all CPUs are still online, charging/thermal and USB remain working,
   and `systemctl is-enabled sleep.target suspend.target` shows the existing masks.
2. Read the driver and find each C2 path without hardcoding Linux CPU numbering:
   ```sh
   cat /sys/devices/system/cpu/cpuidle/current_driver
   for s in /sys/devices/system/cpu/cpu*/cpuidle/state*; do
       [ "$(cat "$s/name" 2>/dev/null)" = C2 ] || continue
       printf '%s disable/usage/time/rejected: ' "$s"
       cat "$s"/{disable,usage,time,rejected} | xargs
   done
   ```
   Expect four C2 paths, `disable=1`, no usage (WFI should increment).
3. With local access and rollback available, set `s` to one reported C2
   directory only (prefer a non-boot CPU), then
   `printf '0\n' | sudo tee "$s/disable"`. Leave the system idle for one
   minute, then confirm the local terminal, networking and normal load still
   respond. Repeat the counter snapshot. Successful C2 usage/time should
   increase without steadily increasing rejects, stalls, IRQ/timer warnings,
   watchdog resets or peripheral regressions. If not, disable C2 before
   changing any other variable. Inspect `dmesg` and pstore after any reset.
4. Restore `printf '1\n' | sudo tee "$s/disable"`. Only after one core passes,
   repeat the test on the other C2 paths one at a time, then together.
   Trigger normal CPU wakeups via screen touch/blanking, timed sleeps,
   intermittent load and USB/SSH traffic. Recheck sensors, Wi-Fi, charger
   telemetry and scheduler/cpufreq behavior. Do not trigger system suspend.
5. Compare unplugged battery discharge trends over repeated, equal-length
   windows with screen state, network and workload held constant. Track C2
   residency and temperature as well as discharge; a usage counter alone
   does not establish power savings. Reboot to reset C2 to disabled or
   restore the known-good BOOT/modules if the device hangs.
