# Galaxy A51: experimental Cortex-A53 C2

The driver exposes C2 on all four Cortex-A53 cores but leaves it disabled at
boot. WFI is used until an operator opts a core in through sysfs after boot.
This keeps early boot off the experimental PSCI C2 path.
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
   matching modules, and boot with the standard configuration. Record `uname -r`,
   `cat /sys/devices/system/cpu/online`, and the boot and power-supply logs.
   Confirm all CPUs are still online, charging/thermal and USB remain working,
   and `systemctl is-enabled sleep.target suspend.target` shows the existing masks.
2. Run the quick read-only post-boot check before changing any C2 switches:
   `python3 scripts/a51-c2-sample.py --check-defaults`. This checks the four
   A51 C2 devices and prints their counters. Passing does not prove residency or
   battery savings. To find individual C2 paths for post-boot opt-in or follow-up:
   ```sh
   for s in /sys/devices/system/cpu/cpu*/cpuidle/state*; do
       [ "$(cat "$s/name" 2>/dev/null)" = C2 ] || continue
       printf '%s disable/usage/time/rejected: ' "$s"
       cat "$s"/{disable,usage,time,rejected} | xargs
       cat "${s%/*}/driver/name"
   done
   ```
   Expect four C2 paths, each with `disable=1` and `default_status=disabled`.
   No C2 path should be reported for the Cortex-A73 CPUs.
3. Confirm that the phone boots and remains responsive with C2 disabled.
   Do not enable any C2 state until basic boot and peripherals are stable.
   A stall on the uniLoader "booting kernel" screen does not, by itself,
   establish how far Linux reached or identify the failing subsystem.
4. For a later on-device test, use a local console and set `s` to one
   previously reported C2 directory; enable only that core with
   `printf '0\n' | sudo tee "$s/disable"`. Sample usage, rejects and residency
   and check screen touch, networking, USB and timed wakeups; do not trigger
   system suspend. Return to WFI using `printf '1\n' | sudo tee "$s/disable"`
   or reboot. The matched CPU1 test does not qualify early-boot or simultaneous
   C2 use. If the device cannot boot, restore the known-good BOOT/modules and
   check pstore if available.

### Compare the reject rate in matched windows

Lifetime counters are not a pass/fail threshold. A user run recorded 69,802
successful entries, 181,777,713 µs of reported C2 residency, and 76,919 rejects
after enabling CPU0 (~52.4% of attempts rejected). That shows successful C2
returns, but does not establish a power saving or identify the cause of rejects.

For a one-core **A/B/A** check, leave C2 disabled on the other three
Cortex-A53 cores and change only the selected core. Set the same screen,
charger, temperature and network conditions, and let the UI settle before
each window. Substitute the actual CPU number below. The sampler reads sysfs
only and does not need sudo:

```sh
python3 scripts/a51-c2-sample.py --cpu 1 --seconds 60 --expect disabled
# Manually re-enable C2 only for the chosen CPU as in step 4.
python3 scripts/a51-c2-sample.py --cpu 1 --seconds 60 --expect enabled
# Manually disable it again as in step 4.
python3 scripts/a51-c2-sample.py --cpu 1 --seconds 60 --expect disabled
# After testing, reboot to restore the disabled default.
```

Record the C2 reject rate per second, usage and time, alongside WFI time and
observable responsiveness. Repeat with the same intermittent workload in all
three windows. Higher rejects/s alone are not proof of a regression, but
consistently high rejects alongside little C2 time, increased discharge under
matched conditions, delayed wakeups, hangs, or new IRQ/timer warnings warrant
disabling C2 and keeping the logs. The sysfs reads are sequential, so time
percentages are approximate. Avoid toggling C2 or bringing CPUs online/offline
during a window. No script here changes settings or energy policy.

The pinned kernel maps PSCI `DENIED` to `-EPERM`; the idle wrapper then reduces
any entry failure to a generic reject. The counter does not distinguish PSCI
denials from CPU PM notifier failures, PMU access failures, or other rejected
entries. The Linux idle loop gives the governor another chance to choose a
state; a rejected entry is not counted as successful WFI or C2 and does not
immediately execute WFI as a fallback. Without evidence identifying the
failure path, do not change the PSCI arguments, vendor timings, or thresholds.

### Compare unplugged battery discharge

In one matched CPU1 run, C2 had 15,252 successful entries, four rejects and
93.8% measured residency; the two C2-disabled controls had 98.3% and 98.9% WFI
residency. That demonstrates stable C2 entry on this test, not lower power.

Repeat the same A/B/A sequence with `--battery --seconds 300` on all three
commands. Run from a local terminal or existing Wi-Fi SSH; leave USB, chargers
and OTG accessories disconnected. Use the same idle or repeatable workload,
brightness, network and applications throughout, and keep battery charge and
temperature in comparable ranges. Allow the same settling time after each
manual C2 toggle. Repeat the A/B/A sequence before drawing a conclusion, then
reboot to restore the standard default. Compare mean discharge power against **both** adjacent
controls and compare the variation among repeated windows. If the difference
is not repeatable or is similar to baseline variation, report no measurable
change.

Battery mode reads the SM5713 fuel gauge's `battery/voltage_now` (µV),
`battery/current_now` (signed µA, negative when discharging), and `battery/temp`
(tenths °C). It checks `battery/status` and `sm5713-charger/online` around every
reading. It estimates whole-device power from voltage × current and integrates
the samples; it does **not** treat `charge_now` (derived from state of charge) as
a direct coulomb counter. Sensor reads are sequential and load between samples
is unobserved; this is a repeatable comparison, not a laboratory power
measurement or a direct measure of CPU power. Charging, unavailable data or
interrupted sampling invalidate the battery estimate (exit 2, idle stats are
still printed when their own checks pass). The sampler makes no sysfs writes.
