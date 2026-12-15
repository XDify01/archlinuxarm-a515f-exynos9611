"""Offline Audio12 acceptance oracle; never touches devices or arms hardware."""
from dataclasses import dataclass
import struct

SLOT_BYTES = 0x300
IPC_SYSTEM = 1
ABOX_BOOT_DONE = 3


def cold_boot_version(slot, *, new_irq_id, armed_epoch, irq_epoch, previous_slot):
    """Require a fresh real IPC_SYSTEM event and changed BOOT_DONE payload.

    The vendor aperture is a 0x300-byte RX slot at 0x22300, with a
    receive ACK at +0x2fc. ACK alone and vendor warm completion do not
    demonstrate a new cold receive. The IRQ epoch is a local monotonic
    event counter, not an on-wire field or a firmware nonce.
    """
    if len(slot) != SLOT_BYTES or len(previous_slot) != SLOT_BYTES:
        raise ValueError("expected complete RX slots")
    if new_irq_id != IPC_SYSTEM or irq_epoch <= armed_epoch:
        raise ValueError("no fresh incoming IPC_SYSTEM IRQ")
    if slot[:24] == previous_slot[:24]:
        raise ValueError("stale or unchanged receipt envelope")
    ipc, _task, msgtype, _p1, _p2, version = struct.unpack_from("<6I", slot)
    if ipc != IPC_SYSTEM or msgtype != ABOX_BOOT_DONE or not version:
        raise ValueError("not a valid cold BOOT_DONE envelope")
    return version


@dataclass(frozen=True)
class Readbacks:
    cpu_request: bool
    cpu_powered: bool
    execution_enabled: bool
    dsp_dma_drained: bool
    irq_synchronized: bool
    ownership_still_valid: bool


def can_release_firmware(after_attempt, first, second):
    """Model the teardown decision, not a programmable device condition.

    A timeout or write error can follow partial execution and is an
    attempted start. WFI has no bearing on this predicate. Future code
    must obtain authoritative readbacks rather than supply assumed flags.
    """
    if first != second or not second.ownership_still_valid:
        return False
    if second.cpu_request or second.cpu_powered or second.execution_enabled:
        return False
    if after_attempt and (not second.dsp_dma_drained or not second.irq_synchronized):
        return False
    return True
