#!/usr/bin/env python3
"""Offline A51 Calliope inventory/assembly; never installs or executes firmware."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

SRAM_SIZE = 0x35000
DRAM_SIZE = 0x1200000
BOOTARGS_OFFSET = 0x22e00
BOOTARGS_SIZE = 512
BOOTARGS = b"init=ab0x vss=1\0"
# Extra order is vendor REV01 order; overlapping extras fail closed.
EXTRAS = {
    "rtdsp.bin": 0x502000,
    "AP_AUDIO_SLSI.bin": 0x7f0000,
    "APBargeIn_AUDIO_SLSI.bin": 0x7ec000,
    "rtdsp_param.bin": 0x582000,
    "APBiBF_AUDIO_SLSI.bin": 0x7ef000,
    "APTV_AUDIO_SLSI.bin": 0x4fac00,
}
OPTIONAL = {"APTV_AUDIO_SLSI.bin"}
# The vendor skips absent extras, but retain the other five as a conservative
# preflight requirement for this specific REV01 firmware set.
FILES = {"calliope_sram.bin": (0, SRAM_SIZE),
         "calliope_dram.bin": (0, DRAM_SIZE),
         **{name: (off, DRAM_SIZE - off) for name, off in EXTRAS.items()}}

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def inventory(roots):
    found = {name: [] for name in FILES}
    errors = []
    warnings = []
    scanned_roots = []
    for root in roots:
        root = root.resolve(strict=True)
        if not root.is_dir():
            raise ValueError(f"not a directory: {root}")
        scanned_roots.append(str(root))
        def onerror(e):
            errors.append(str(e))
        for folder, _, names in os.walk(root, followlinks=False, onerror=onerror):
            for name in names:
                if name not in FILES:
                    continue
                p = Path(folder, name)
                try:
                    resolved = p.resolve(strict=True)
                    if not resolved.is_relative_to(root) or not resolved.is_file():
                        raise ValueError(f"not an in-tree regular file: {p}")
                    size = resolved.stat().st_size
                    if not 0 < size <= FILES[name][1]:
                        raise ValueError(f"invalid size {size} for {p}")
                    found[name].append({"path": str(p), "size": size,
                                        "sha256": digest(resolved)})
                except (OSError, ValueError) as e:
                    errors.append(str(e))
    selected = {}
    for name, entries in found.items():
        if not entries:
            if name in OPTIONAL:
                warnings.append(f"optional firmware absent: {name}")
            else:
                errors.append(f"missing: {name}")
        elif len({(e["size"], e["sha256"]) for e in entries}) != 1:
            errors.append(f"conflicting candidates: {name}")
        else:
            selected[name] = entries[0]
    ranges = sorted((off, off + selected[n]["size"], n)
                    for n, off in EXTRAS.items() if n in selected)
    if "calliope_sram.bin" in selected and selected["calliope_sram.bin"]["size"] > 0x22000:
        errors.append("primary SRAM overlaps IPC/bootargs region")
    if "calliope_dram.bin" in selected and any(start < selected["calliope_dram.bin"]["size"] for start, _, _ in ranges):
        errors.append("primary DRAM overlaps extra firmware")
    for (_, end, a), (start, _, b) in zip(ranges, ranges[1:]):
        if end > start:
            errors.append(f"extra overlap: {a} / {b}")
    return {"ready_for_offline_assembly": not errors,
            "provenance_warning": "Sizes and hashes do not establish firmware ABI or stock build provenance.",
            "sram_size": SRAM_SIZE, "dram_size": DRAM_SIZE,
            "extras": EXTRAS, "candidates": found, "selected": selected,
            "scanned_roots": scanned_roots, "optional": sorted(OPTIONAL),
            "warnings": warnings, "errors": errors}

def stage(report, destination):
    if not report["ready_for_offline_assembly"]:
        raise ValueError("inventory not valid")
    destination.mkdir(parents=False, exist_ok=False)
    raw = destination / "raw"
    raw.mkdir()
    for name, entry in report["selected"].items():
        target = raw / name
        shutil.copyfile(entry["path"], target)
        if target.stat().st_size != entry["size"] or digest(target) != entry["sha256"]:
            raise ValueError(f"source changed during copy: {name}")
    sram = bytearray(SRAM_SIZE)
    dram = bytearray(DRAM_SIZE)
    for buf, name in ((sram, "calliope_sram.bin"), (dram, "calliope_dram.bin")):
        data = (raw / name).read_bytes()
        buf[:len(data)] = data
    # Explicit zero-padding rather than vendor's fixed-size DT string overread.
    sram[BOOTARGS_OFFSET:BOOTARGS_OFFSET + BOOTARGS_SIZE] = BOOTARGS.ljust(BOOTARGS_SIZE, b"\0")
    for name, off in EXTRAS.items():
        if name not in report["selected"]:
            continue
        data = (raw / name).read_bytes()
        dram[off:off + len(data)] = data
    for name, buf in (("sram-offline.bin", sram), ("dram-offline.bin", dram)):
        (destination / name).write_bytes(buf)
    report["offline_images"] = {n: digest(destination / n) for n in ("sram-offline.bin", "dram-offline.bin")}
    (destination / "manifest.json").write_text(json.dumps(report, indent=2) + "\n")

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path, nargs="+", help="read-only extracted matching stock vendor/odm trees")
    p.add_argument("--stage", type=Path, help="optional NEW local output directory for offline images and raw files")
    a = p.parse_args()
    try:
        report = inventory(a.root)
        if a.stage and report["ready_for_offline_assembly"]:
            stage(report, a.stage)
        print(json.dumps(report, indent=2))
        return 0 if report["ready_for_offline_assembly"] else 2
    except (OSError, ValueError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
