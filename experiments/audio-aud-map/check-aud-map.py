#!/usr/bin/env python3
"""Check the A51 diagnostic output. Does not talk to the device."""
import argparse
import re
import sys
from pathlib import Path

MARKER = "a51-aud-fvmap-v1"
STATUS = {
    "unstable": "ACPM table changed during capture; the sample cannot be used.",
    "no-attached-dvfs-plugin": "No attached, persistent ACPM DVFS plugin was found.",
    "no-aud-levels": "The ACPM table supplied no AUD DVFS levels.",
    "malformed-fvmap": "The firmware data did not match the pinned, bounded layout.",
    "unsupported-sram-layout": "The driver did not recognize the ACPM SRAM layout.",
}
PRESENT_KEYS = {"domain", "levels", "type_raw", "init_level_raw", "vendor_boot_khz"}


def read_capture(path):
    with path.open("rb") as f:
        raw = f.read(4097)
    if len(raw) > 4096:
        raise ValueError("capture is too large")
    lines = raw.decode("ascii").splitlines()
    if len(lines) < 2 or lines[0] != MARKER or not lines[1].startswith("status="):
        raise ValueError(f"not an A51 AUD snapshot: {path.name}")
    status = lines[1][len("status="):]
    if status in STATUS and len(lines) == 2:
        return status, {}, {}
    if status != "present":
        raise ValueError(f"unexpected status in {path.name}")
    meta = {}
    opps = {}
    for line in lines[2:]:
        if m := re.fullmatch(r"([a-z_]+)=([0-9]{1,7})", line):
            key, text_value = m.groups()
            if key not in PRESENT_KEYS or key in meta:
                raise ValueError(f"unknown or duplicate field: {key}")
            meta[key] = int(text_value)
        elif m := re.fullmatch(r"opp ([0-9]{1,7}) ([0-9]{1,7})", line):
            rate, volt = map(int, m.groups())
            if not 0 < rate <= 3000000 or not 0 < volt <= 2000000 or rate in opps:
                raise ValueError("invalid or duplicate OPP")
            opps[rate] = volt
        else:
            raise ValueError("unrecognized row")
    if set(meta) != PRESENT_KEYS or not 1 <= len(opps) == meta["levels"] <= 32:
        raise ValueError("missing fields or inconsistent OPP count")
    if (meta["domain"] != 8 or meta["vendor_boot_khz"] != 1180000 or
            meta["type_raw"] > 255 or meta["init_level_raw"] > 255):
        raise ValueError("unexpected AUD domain metadata")
    return status, meta, opps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("captures", type=Path, nargs=2,
                        help="two independently collected a51_aud_fvmap snapshots")
    args = parser.parse_args()
    try:
        status, meta, opps = read_capture(args.captures[0])
        if read_capture(args.captures[1]) != (status, meta, opps):
            raise ValueError("snapshots disagree")
    except (OSError, ValueError) as err:
        print(f"INVALID: {err}", file=sys.stderr)
        return 1
    if status != "present":
        print(f"BLOCKED: {STATUS[status]}")
        return 2
    boot = meta["vendor_boot_khz"]
    if boot not in opps:
        print(f"BLOCKED: {boot} kHz is not in the reported AUD table.")
        return 2
    print(f"AUD boot OPP advertised: {boot} kHz / {opps[boot]} µV.")
    print("Table evidence only: not a live rate or voltage, no DSP boot attempted.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
