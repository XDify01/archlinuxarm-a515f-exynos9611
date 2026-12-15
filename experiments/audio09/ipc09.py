#!/usr/bin/env python3
"""Offline decoder for an ABOX IPC mailbox captured by a future transport."""
import struct

SLOT_SIZE = 0x300
PAYLOAD_SIZE = SLOT_SIZE - 4
TX_OFFSET, RX_OFFSET = 0x22000, 0x22300
TX_ACK, RX_ACK = 0x222fc, 0x225fc
IPC_SYSTEM, ABOX_BOOT_DONE = 1, 3

def decode_system(slot):
    if len(slot) != SLOT_SIZE:
        raise ValueError("expected exactly 768 bytes including ACK")
    ipcid, task, msgtype, p1, p2, p3 = struct.unpack_from("<6I", slot)
    if ipcid != IPC_SYSTEM:
        raise ValueError("not a system IPC message")
    return {"ipcid": ipcid, "task": task, "msgtype": msgtype,
            "param1": p1, "param2": p2, "param3": p3,
            "ack": struct.unpack_from("<I", slot, PAYLOAD_SIZE)[0],
            "boot_done": msgtype == ABOX_BOOT_DONE,
            "version": p3.to_bytes(4, "big").decode("ascii", errors="replace") if msgtype == ABOX_BOOT_DONE else None}

def encode_system(msgtype, task=0, param1=0, param2=0, param3=0):
    # Wire payload excludes the last 4-byte ACK even though vendor sizeof is 768.
    result = bytearray(PAYLOAD_SIZE)
    struct.pack_into("<6I", result, 0, IPC_SYSTEM, task, msgtype, param1, param2, param3)
    return bytes(result)
