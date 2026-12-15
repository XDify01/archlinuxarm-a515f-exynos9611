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
   for s in /sys/devices/system/cpu/cpu*/cpuidle/state*; do
       [ "$(cat "$s/name" 2>/dev/null)" = C2 ] || continue
       printf '%s disable/usage/time/rejected: ' "$s"
       cat "$s"/{disable,usage,time,rejected} | xargs
       cat "${s%/*}/driver/name"
   done
   ```
   Expect four C2 paths, `disable=1`, no usage (WFI should increment).
3. With local access and rollback available, set `s` to one reported C2
   directory only (prefer a non-boot CPU), then
   `printf '0\n' | sudo tee "$s/disable"`. Leave the system idle for one
   minute, then confirm the local terminal, networking and normal load still
   respond. Repeat the counter snapshot. Successful C2 usage/time should
   increase. Record any rejects along with stalls, IRQ/timer warnings,
   watchdog resets or peripheral regressions (see the matched-window test below). If not, disable C2 before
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

### Compare the reject rate in matched windows

Lifetime counters are not a pass/fail threshold. A user run recorded 69,802
successful entries, 181,777,713 µs of reported C2 residency, and 76,919 rejects
after enabling CPU0 (~52.4% of attempts rejected). That shows successful C2
returns, but does not establish a power saving or identify the cause of rejects.

Run an **A/B/A** check with only one C2 state under test. Set the same screen,
charger, temperature and network conditions, and let the UI settle before
each window. Substitute the actual CPU number below. The sampler reads sysfs
only and does not need sudo:

```sh
python3 scripts/a51-c2-sample.py --cpu 1 --seconds 60 --expect disabled
# Manually enable C2 only for the chosen CPU as in step 3.
python3 scripts/a51-c2-sample.py --cpu 1 --seconds 60 --expect enabled
# Manually disable it again as in step 4.
python3 scripts/a51-c2-sample.py --cpu 1 --seconds 60 --expect disabled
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
restore C2 to disabled. Compare mean discharge power against **both** adjacent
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
