#!/usr/bin/env python3
"""Read a bounded interval of Galaxy A51 cpuidle stats; never change sysfs."""
import argparse
import sys
import time
from pathlib import Path

SYS_CPU = Path("/sys/devices/system/cpu")
SYS_POWER = Path("/sys/class/power_supply")
BATTERY_STEP = 5
COUNTERS = ("usage", "rejected", "time")


def read(path):
    return path.read_text(encoding="ascii").strip()


def snapshot(root, cpu, expected):
    online = read(root / "online")
    if not any(int(bounds[0]) <= cpu <= int(bounds[-1])
               for bounds in (part.split("-") for part in online.split(","))):
        raise ValueError(f"cpu{cpu} is offline")
    driver_path = root / f"cpu{cpu}/cpuidle/driver/name"
    driver = read(driver_path)
    if driver != "a51_core_idle":
        raise ValueError(f"unexpected cpuidle driver: {driver}")
    states = {}
    for path in (root / f"cpu{cpu}/cpuidle").glob("state*"):
        name = read(path / "name")
        if name in ("WFI", "C2"):
            if name in states:
                raise ValueError(f"duplicate {name} state")
            disabled = int(read(path / "disable"))
            counts = tuple(int(read(path / field)) for field in COUNTERS)
            if disabled not in (0, 1) or any(count < 0 for count in counts):
                raise ValueError(f"invalid sysfs values for {name}")
            states[name] = (path.name, disabled, counts)
    if states.keys() != {"WFI", "C2"}:
        raise ValueError(f"cpu{cpu} does not expose both WFI and A51 C2")
    if states["WFI"][1] or states["C2"][1] != expected:
        raise ValueError("idle states do not match requested control (WFI) or trial (C2)")
    return online, states


def check_defaults(root):
    """Verify four online A51 C2 devices, without waiting or writing."""
    found = []
    for cpu_dir in root.glob("cpu[0-9]*"):
        driver = cpu_dir / "cpuidle/driver/name"
        if not driver.is_file() or read(driver) != "a51_core_idle":
            continue
        cpu = int(cpu_dir.name[3:])
        _, states = snapshot(root, cpu, expected=1)
        path, _, (usage, rejected, residency) = states["C2"]
        if read(cpu_dir / "cpuidle" / path / "default_status") != "disabled":
            raise ValueError(f"cpu{cpu} C2 is not disabled by default")
        found.append((cpu, usage, rejected, residency))
    if len(found) != 4:
        raise ValueError(f"expected four online A51 C2 devices, found {len(found)}")
    print("Four A51 Cortex-A53 cores: C2 disabled by default and currently disabled")
    print("CPU C2_entered C2_rejected C2_time_us (lifetime counters)")
    for cpu, usage, rejected, residency in sorted(found):
        print(f"cpu{cpu} {usage} {rejected} {residency}")


def delta(start, end):
    if start[0] != end[0]:
        raise ValueError("online CPUs changed during the sample")
    result = {}
    for name in start[1]:
        old_path, old_disabled, old_counts = start[1][name]
        new_path, new_disabled, new_counts = end[1][name]
        if (old_path, old_disabled) != (new_path, new_disabled):
            raise ValueError(f"{name} state changed")
        counts = tuple(y - x for x, y in zip(old_counts, new_counts))
        if any(count < 0 for count in counts):
            raise ValueError(f"{name} counters reset during the sample")
        result[name] = counts
    return result


def battery_read(root):
    battery = root / "battery"
    online = root / "sm5713-charger/online"
    status = battery / "status"

    def check_discharge():
        if read(online) != "0" or read(status) != "Discharging":
            raise ValueError("battery is not discharging with charger offline")

    check_discharge()
    voltage, current, temp = (int(read(battery / name))
                              for name in ("voltage_now", "current_now", "temp"))
    check_discharge()
    if voltage <= 0 or current >= 0:
        raise ValueError("gauge voltage/current is unavailable or not discharging")
    # Gauge reports uV, signed uA, and pack temperature in tenths of a degree C.
    return time.monotonic(), -current / 1000, -voltage * current / 1e9, temp


def battery_summary(points):
    elapsed = points[-1][0] - points[0][0]
    if elapsed <= 0:
        raise ValueError("battery window has no duration")
    mah = mwh = 0
    for first, last in zip(points, points[1:]):
        seconds = last[0] - first[0]
        if not 0 < seconds <= 2 * BATTERY_STEP:
            raise ValueError("battery sample gap exceeded ten seconds")
        mah += (first[1] + last[1]) * seconds / 7200
        mwh += (first[2] + last[2]) * seconds / 7200
    temps = [sample[3] / 10 for sample in points]
    return (f"Battery estimate: {len(points)} readings / {elapsed:.1f} s; "
            f"{mah:.2f} mAh, {mwh:.2f} mWh; mean {mwh * 3600 / elapsed:.1f} mW; "
            f"pack {min(temps):.1f}–{max(temps):.1f} °C")


def sample_battery(root, seconds):
    start = time.monotonic()
    end = start + seconds
    points = []
    try:
        for offset in (*range(0, seconds, BATTERY_STEP), seconds):
            time.sleep(max(0, start + offset - time.monotonic()))
            points.append(battery_read(root))
        return battery_summary(points), False
    except (OSError, ValueError) as exc:
        # Preserve the full CPU window but do not estimate from partial data.
        time.sleep(max(0, end - time.monotonic()))
        return f"Battery estimate unavailable: {exc}", True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--cpu", type=int)
    mode.add_argument("--check-defaults", action="store_true",
                      help="check all four supported cores without measuring an interval")
    parser.add_argument("--seconds", type=int, help="interval length (default: 60)")
    parser.add_argument("--expect", choices=("disabled", "enabled"))
    parser.add_argument("--battery", action="store_true",
                        help="also sample unplugged SM5713 battery discharge every five seconds")
    args = parser.parse_args()
    if args.check_defaults:
        if args.expect or args.battery or args.seconds is not None:
            parser.error("--check-defaults does not take sampling options")
        try:
            check_defaults(SYS_CPU)
        except (OSError, ValueError) as exc:
            parser.exit(1, f"Default-state check failed: {exc}\n")
        return
    if args.seconds is None:
        args.seconds = 60
    if not args.expect:
        parser.error("--expect is required with --cpu")
    if args.cpu < 0 or not 1 <= args.seconds <= 300:
        parser.error("CPU must be nonnegative and sample length must be 1–300 seconds")

    if args.battery and args.seconds < 60:
        parser.error("use at least 60 seconds for a battery sample")

    battery_report, battery_failed = None, False
    expected = int(args.expect == "disabled")
    try:
        before = snapshot(SYS_CPU, args.cpu, expected)
        start = time.monotonic_ns()
        if args.battery:
            battery_report, battery_failed = sample_battery(SYS_POWER, args.seconds)
        else:
            time.sleep(args.seconds)
        elapsed = (time.monotonic_ns() - start) / 1e9
        after = snapshot(SYS_CPU, args.cpu, expected)
        states = delta(before, after)
        if expected and any(states["C2"]):
            raise ValueError("C2 counters changed during the disabled control")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Sample invalid: {exc}\n")
    except KeyboardInterrupt:
        parser.exit(130, "Sample interrupted\n")

    print(f"cpu{args.cpu} C2 {args.expect} | elapsed {elapsed:.3f} s")
    print("state entered rejected time_us entered/s rejected/s rejection% measured_time%")
    for name in ("WFI", "C2"):
        entered, rejected, residency = states[name]
        attempts = entered + rejected
        ratio = f"{100 * rejected / attempts:.1f}" if attempts else "n/a"
        print(f"{name:5} {entered:7} {rejected:8} {residency:8}"
              f" {entered/elapsed:9.1f} {rejected/elapsed:10.1f}"
              f" {ratio:>10} {residency / (elapsed * 10000):14.1f}")
    if battery_report is not None:
        print(battery_report, file=sys.stderr if battery_failed else sys.stdout)
    if battery_failed:
        sys.exit(2)


if __name__ == "__main__":
    main()
