#!/usr/bin/env python3
"""Validate the pinned A51 REV01 CHUB firmware pair without installing it."""

import argparse
import hashlib
from pathlib import Path
import stat
import struct
import sys

SRAM_SIZE = 0x40000
MAP_OFFSET = 0x100
MAP = struct.Struct("<16s14I2H")
IPC_VERSION = 181024

# Binary files in firmware/sensorhub at the pinned Samsung vendor revision.
PINS = {
    "shub_bl.fw": (
        1008,
        "f557ce69d0bc586312b7140aa88c47679d9766fedb4709a3e2ef14742dc456b7",
    ),
    "shub_exynos9611_a51.fw": (
        163476,
        "4b2a938ccb65e2a127c77edd1a89960a44f9bd7cafc915e4407f23139d55e87d",
    ),
}


def read_pinned(path):
    size, expected = PINS[path.name]
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError(f"{path.name}: not a regular file")
    with path.open("rb") as firmware:
        blob = firmware.read(size + 1)
    if len(blob) != size:
        raise ValueError(f"{path.name}: expected {size} bytes")
    if hashlib.sha256(blob).hexdigest() != expected:
        raise ValueError(f"{path.name}: SHA-256 does not match the pinned image")
    return blob


def parse_layout(boot, os_size):
    if len(boot) < MAP_OFFSET + MAP.size:
        raise ValueError("truncated CHUB boot argument map")
    magic, abi, *fields = MAP.unpack_from(boot, MAP_OFFSET)
    if magic.split(b"\0", 1)[0] != b"Nanohub OS" or abi != IPC_VERSION:
        raise ValueError("unexpected CHUB boot map magic or IPC version")

    # The fields are consecutive (start, end) pairs.
    names = ("boot", "os", "ipc", "ram", "shared", "dump")
    regions = dict(zip(names, zip(fields[0:12:2], fields[1:12:2])))
    for name, (start, end) in regions.items():
        if not 0 <= start < end <= SRAM_SIZE or (start | end) & 3:
            raise ValueError(f"{name}: invalid CHUB SRAM bounds/alignment")

    boot_start, boot_end = regions["boot"]
    os_start, os_end = regions["os"]
    ipc_start, ipc_end = regions["ipc"]
    ram_start, ram_end = regions["ram"]
    shared_start, shared_end = regions["shared"]
    dump_start, dump_end = regions["dump"]
    if not (
        boot_start == dump_start == 0
        and boot_end == os_start
        and os_end == ipc_start
        and ipc_end == ram_start <= shared_start < shared_end == ram_end
        and ram_end == dump_end == SRAM_SIZE
    ):
        raise ValueError("unexpected CHUB SRAM layout")
    if len(boot) > boot_end or not 0 < os_size <= os_end - os_start:
        raise ValueError("firmware image does not fit its CHUB SRAM region")
    # Vendor AP IPC ABI: two 16-slot data rings (16-byte control, a 4-byte
    # size and 769-byte payload rounded up to a 4-byte boundary per slot),
    # two 30-entry event rings (12 bytes/entry, 20-byte control), 12 bytes of
    # debug state, 20-byte log control, and a 96-byte persistent area.
    chan_stride = (4 + 769 + 3) & ~3
    ipc_overhead = 2 * (16 + 16 * chan_stride) + 2 * (30 * 12 + 20) + 12 + 20 + 96
    if ipc_end - ipc_start <= ipc_overhead:
        raise ValueError("CHUB IPC region has no usable log space")
    return abi, regions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware_dir", type=Path, help="directory containing both CHUB firmware files")
    args = parser.parse_args()
    try:
        boot = read_pinned(args.firmware_dir / "shub_bl.fw")
        os = read_pinned(args.firmware_dir / "shub_exynos9611_a51.fw")
        abi, regions = parse_layout(boot, len(os))
    except (OSError, ValueError) as exc:
        print(f"CHUB firmware preflight failed: {exc}", file=sys.stderr)
        return 1

    print(f"Galaxy A51 REV01 pinned CHUB firmware pair verified (IPC {abi})")
    for name, (start, end) in regions.items():
        print(f"{name:6s} 0x{start:05x}..0x{end:05x} (exclusive)")
    print("File validation only: no firmware was installed or started.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
