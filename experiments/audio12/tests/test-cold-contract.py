#!/usr/bin/env python3
"""Test launch/cleanup evidence rules offline without assuming a working DSP."""
from dataclasses import replace
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from offline_boot_contract import Readbacks, can_release_firmware, cold_boot_version


def rx(ipc=1, msg=3, version=0x41424344, ack=0):
    buf = bytearray(768)
    struct.pack_into("<6I", buf, 0, ipc, 0, msg, 0, 0, version)
    struct.pack_into("<I", buf, 764, ack)
    return bytes(buf)


older = bytes(768)
valid = rx()
assert cold_boot_version(valid, new_irq_id=1, armed_epoch=7, irq_epoch=8,
                         previous_slot=older) == 0x41424344
for frame, irq, epoch, previous in (
    (valid[:-1], 1, 8, older),                 # truncated
    (valid, 1, 7, older),                      # no new IRQ
    (valid, None, 8, older),                   # synthetic/warm completion
    (valid, 2, 8, older),                      # not IPC_SYSTEM
    (rx(ack=1), 1, 8, valid),                  # ACK only / stale envelope
    (older, 1, 8, valid),                      # blank RX
    (rx(ipc=2), 1, 8, older),                  # wrong payload category
    (rx(msg=2), 1, 8, older),                  # resume != boot done
    (rx(version=0), 1, 8, older),              # invalid version word
):
    try:
        cold_boot_version(frame, new_irq_id=irq, armed_epoch=7, irq_epoch=epoch,
                          previous_slot=previous)
    except ValueError:
        pass
    else:
        raise AssertionError("false cold boot success")

safe = Readbacks(False, False, False, True, True, True)
assert can_release_firmware(True, safe, safe)
for unsafe in (
    replace(safe, cpu_request=True),
    replace(safe, cpu_powered=True),
    replace(safe, execution_enabled=True),
    replace(safe, dsp_dma_drained=False),
    replace(safe, irq_synchronized=False),
    replace(safe, ownership_still_valid=False),
):
    assert not can_release_firmware(True, unsafe, unsafe)
    assert not can_release_firmware(True, safe, unsafe)
before_attempt = replace(safe, dsp_dma_drained=False, irq_synchronized=False)
assert can_release_firmware(False, before_attempt, before_attempt)
assert not can_release_firmware(True, before_attempt, before_attempt)
print("Audio12 cold IPC freshness and cleanup fixtures passed")
