#!/usr/bin/env python3
"""Read-only CHUB resource snapshot on the Galaxy A51 REV01 Linux target."""

from pathlib import Path
import re
import sys

# Inclusive physical intervals: vendor exynos9610.dts, contexthub_0, lines 3572–3579.
RESOURCES = (
    ("mailbox", 0x11980000, 0x119801FF),
    ("sram", 0x11200000, 0x1123FFFF),
    ("dumpgpr", 0x111F0000, 0x111F00FF),
    ("chub_reset", 0x11863D20, 0x11863D2F),
    ("chub_baaw", 0x11100000, 0x111000FF),
    ("cmu_chub_qch", 0x11003010, 0x1100301F),
)
COMPATIBLE = b"samsung,exynos-nanohub"
REV01_MODEL = b"Samsung A51 EUR OPEN REV01 based on Exynos9611"
MEMORY_LINE = re.compile(r"\s*([0-9a-fA-F]+)-([0-9a-fA-F]+)\s*:\s*(.+)")
CHUB_IRQ = re.compile(r"chub|nanohub|ssp[-_ ]?sensor|shub", re.IGNORECASE)


def iomem_ranges(text):
    """Ignore masked all-zero addresses; preserve nested Linux resource names."""
    ranges = []
    for line in text.splitlines():
        match = MEMORY_LINE.fullmatch(line)
        if match:
            start, end = (int(value, 16) for value in match.groups()[:2])
            if end > 0 and start <= end:
                ranges.append((start, end, match[3]))
    return ranges


def report_iomem(text):
    ranges = iomem_ranges(text)
    if not ranges:
        print("Linux /proc/iomem: unavailable, empty or addresses redacted; no ownership conclusion.")
        return
    for name, start, end in RESOURCES:
        print(f"{name:13s} {start:08x}-{end:08x} vendor physical range")
        overlaps = [(lo, hi, label) for lo, hi, label in ranges if lo <= end and hi >= start]
        for lo, hi, label in overlaps:
            print(f"  Linux resource overlap: {lo:08x}-{hi:08x} {label}")
        if not overlaps:
            print("  No overlap visible; this does not establish access or ownership.")


def read_optional(path):
    try:
        return path.read_text(encoding="ascii", errors="replace")
    except OSError:
        return ""


def report_dt(dt):
    candidates = []
    for prop in sorted(dt.rglob("compatible")):
        try:
            if COMPATIBLE in prop.read_bytes().split(b"\0"):
                candidates.append(prop.parent)
        except OSError:
            continue
    if not candidates:
        print("Live DT: no vendor-compatible CHUB node (expected on the baseline).")
    for node in candidates:
        status = read_optional(node / "status").rstrip("\0") or "not specified"
        print(f"Live DT: /{node.relative_to(dt)} status={status}; presence is not liveness.")


def report_chip_telemetry():
    for name in ("battery", "sm5713-charger"):
        data = Path("/sys/class/power_supply") / name
        temp = read_optional(data / "temp").strip()
        line = f"{name}: temp_deciC={temp or 'unavailable'}"
        if name == "battery":
            voltage = read_optional(data / "voltage_now").strip()
            line += f", voltage_uV={voltage or 'unavailable'}"
        print(line)


def report_cmgp_counts(root):
    # clk debugfs exposes cached software counts; don't read provider rates.
    for name in ("mux_cmgp_i2c", "div_clk_cmgp_i2c"):
        path = root / name
        prepare = read_optional(path / "clk_prepare_count").strip()
        enable = read_optional(path / "clk_enable_count").strip()
        if prepare or enable:
            print(f"CMGP software count only, {name}: prepare={prepare or 'unavailable'}, enable={enable or 'unavailable'}")


def main():
    dt = Path("/sys/firmware/devicetree/base")
    try:
        model = (dt / "model").read_bytes().rstrip(b"\0")
    except OSError as exc:
        print(f"Cannot identify A51 REV01 from live DT: {exc}", file=sys.stderr)
        return 2
    if model != REV01_MODEL:
        print("Not the A51 EUR OPEN REV01 builder device tree; refusing to infer resources.", file=sys.stderr)
        return 2

    print(f"Model: {model.decode('ascii')}")
    print(f"Kernel: {read_optional(Path('/proc/sys/kernel/osrelease')).strip() or 'unavailable'}")
    report_dt(dt)
    report_iomem(read_optional(Path("/proc/iomem")))
    print("Vendor interrupt reference: GIC SPI 39 (mailbox), SPI 111 (watchdog); not Linux IRQ numbers.")
    irq_text = read_optional(Path("/proc/interrupts"))
    registrations = [line.strip() for line in irq_text.splitlines() if CHUB_IRQ.search(line)]
    if registrations:
        print("Linux interrupt rows matching CHUB-related names:")
        print("\n".join(registrations))
    elif irq_text:
        print("No Linux interrupt names matching CHUB; absence is not evidence of power-off.")
    else:
        print("Linux /proc/interrupts unavailable or empty.")
    report_cmgp_counts(Path("/sys/kernel/debug/clk"))
    report_chip_telemetry()
    print("Passive snapshot only: no direct MMIO, GPIO, clock or firmware operations; ALIVE not checked.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
