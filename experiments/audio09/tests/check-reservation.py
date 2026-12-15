#!/usr/bin/env python3
"""Verify the opt-in reservation and both consumers in a decompiled A51 DTB."""
import re
import sys
from pathlib import Path

s = Path(sys.argv[1]).read_text()

def node(name):
    m = re.search(r"(?m)^\s*" + re.escape(name) + r"\s*\{([^{}]*)\}", s)
    if not m:
        sys.exit(f"Missing {name} in compiled DTB")
    return m.group(1)

def cells(body, prop):
    found = re.search(r"(?m)^\s*" + re.escape(prop) + r"\s*=\s*<([^>]+)>;", body)
    return [int(x, 0) for x in found[1].split()] if found else None

body = node("abox09-firmware")
for prop, expected in (
    ("size", [0x1a00000]), ("alignment", [0, 0x100000]),
    ("alloc-ranges", [0, 0x80000000, 0x3ab00000]),
):
    if cells(body, prop) != expected:
        sys.exit(f"Invalid ABOX {prop} in compiled DTB")
if not re.search(r"(?m)^\s*no-map;", body) or re.search(r"(?m)^\s*reusable;", body):
    sys.exit("ABOX reservation must be no-map and non-reusable")
phandle = cells(body, 'phandle')
if not phandle or len(phandle) != 1 or phandle[0] == 0:
    sys.exit("ABOX firmware reservation lacks a phandle")
for consumer in ("abox09-clock", "abox09-preflight"):
    if cells(node(consumer), "memory-region") != phandle:
        sys.exit(f"Incorrect ABOX memory-region reference on {consumer}")
print("ABOX reservation and DTB consumer phandles verified")
