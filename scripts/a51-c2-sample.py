#!/usr/bin/env python3
"""Read a bounded interval of Galaxy A51 cpuidle stats; never change sysfs."""
import argparse
import sys
import time
from pathlib import Path

SYS_CPU = Path("/sys/devices/system/cpu")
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpu", required=True, type=int)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--expect", required=True, choices=("disabled", "enabled"))
    args = parser.parse_args()
    if args.cpu < 0 or not 1 <= args.seconds <= 300:
        parser.error("CPU must be nonnegative and sample length must be 1–300 seconds")

    expected = int(args.expect == "disabled")
    try:
        before = snapshot(SYS_CPU, args.cpu, expected)
        start = time.monotonic_ns()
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


if __name__ == "__main__":
    main()
