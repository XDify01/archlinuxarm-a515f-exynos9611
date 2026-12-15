#!/usr/bin/env python3
"""Validate queue metadata from a synthetic or previously exported A51 IPC181024 area."""

import argparse
import os
import stat
import struct

IPC_BYTES = 0x30000 - 0x29400
DATA_SLOTS = 16
MAX_PACKET = 769
DATA_SLOT_BYTES = (4 + MAX_PACKET + 3) & ~3
DATA_RING_BYTES = 16 + DATA_SLOTS * DATA_SLOT_BYTES
EVENT_SLOTS = 30
EVENT_ENTRY_BYTES = 12
EVENT_ENTRIES_BYTES = EVENT_SLOTS * EVENT_ENTRY_BYTES
EVENT_RING_BYTES = EVENT_ENTRIES_BYTES + 20
U32 = struct.Struct("<I")
DATA_CONTROL = struct.Struct("<4I")
EVENT_CONTROL = struct.Struct("<5I")


def check_indices(eq, dq, capacity, name):
    if not (0 <= eq < capacity and 0 <= dq < capacity):
        raise ValueError(f"{name}: queue index out of range (eq={eq}, dq={dq})")


def analyze(blob):
    """Return metadata only; never interpret inactive slots or sensor payloads."""
    if len(blob) != IPC_BYTES:
        raise ValueError(f"expected exactly {IPC_BYTES} bytes (IPC area only, not entire SRAM)")

    summary = {}
    for index, direction in enumerate(("c2a", "a2c")):
        base = index * DATA_RING_BYTES
        eq, dq, _, _ = DATA_CONTROL.unpack_from(blob, base)
        check_indices(eq, dq, DATA_SLOTS, f"{direction} data")
        lengths = []
        for slot in range((eq - dq) % DATA_SLOTS):
            off = base + DATA_CONTROL.size + ((dq + slot) % DATA_SLOTS) * DATA_SLOT_BYTES
            length, = U32.unpack_from(blob, off)
            if length > MAX_PACKET:
                raise ValueError(f"{direction} data: length {length} exceeds {MAX_PACKET}")
            lengths.append(length)

        base = 2 * DATA_RING_BYTES + index * EVENT_RING_BYTES
        eq, dq, full, _, _ = EVENT_CONTROL.unpack_from(blob, base + EVENT_ENTRIES_BYTES)
        check_indices(eq, dq, EVENT_SLOTS, f"{direction} events")
        if full not in (0, 1):
            raise ValueError(f"{direction} events: invalid full flag {full}")
        if full and eq != dq:
            raise ValueError(f"{direction} events: full flag disagrees with indices; snapshot may not be quiescent")
        event_count = EVENT_SLOTS if full else (eq - dq) % EVENT_SLOTS
        summary[direction] = (lengths, event_count)
    return summary


def read_image(path):
    # Only a pre-existing regular file of exact size. This is not a capture tool.
    if not stat.S_ISREG(os.stat(path).st_mode):
        raise ValueError("input must be a regular IPC fixture file")
    with open(path, "rb", opener=lambda p, flags: os.open(p, flags | os.O_NONBLOCK)) as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size != IPC_BYTES:
            raise ValueError(f"input must be a regular {IPC_BYTES}-byte IPC fixture file")
        return file.read(IPC_BYTES + 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="existing offline IPC-area fixture, not a device or entire SRAM")
    args = parser.parse_args()
    try:
        result = analyze(read_image(args.image))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"IPC fixture rejected: {exc}\n")
    for direction, (lengths, events) in result.items():
        print(f"{direction}: {len(lengths)} data, lengths={lengths}; {events} events")
    print("Queue bounds only; does not identify firmware or prove a live hub.")


if __name__ == "__main__":
    main()
