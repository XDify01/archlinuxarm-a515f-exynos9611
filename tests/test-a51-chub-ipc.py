#!/usr/bin/env python3
from pathlib import Path
import runpy
import tempfile
import unittest

ipc = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/check-a51-chub-ipc.py"))


class IpcFixtureTest(unittest.TestCase):
    def test_queue_bounds(self):
        analyze = ipc["analyze"]
        blob = bytearray(ipc["IPC_BYTES"])
        self.assertEqual(analyze(blob), {"c2a": ([], 0), "a2c": ([], 0)})
        slot0 = ipc["DATA_CONTROL"].size
        slot15 = slot0 + 15 * ipc["DATA_SLOT_BYTES"]
        u32 = ipc["U32"]
        u32.pack_into(blob, slot0, 0xffffffff)  # Inactive/stale.
        self.assertEqual(analyze(blob)["c2a"], ([], 0))
        ipc["DATA_CONTROL"].pack_into(blob, 0, 1, 15, 0, 0)
        u32.pack_into(blob, slot15, 769)
        u32.pack_into(blob, slot0, 4)
        ctrl = 2 * ipc["DATA_RING_BYTES"] + ipc["EVENT_RING_BYTES"] + ipc["EVENT_ENTRIES_BYTES"]
        event = ipc["EVENT_CONTROL"]
        event.pack_into(blob, ctrl, 1, 29, 0, 0, 0)
        self.assertEqual(analyze(blob), {"c2a": ([769, 4], 0), "a2c": ([], 2)})
        event.pack_into(blob, ctrl, 29, 29, 1, 0, 0)
        self.assertEqual(analyze(blob)["a2c"], ([], 30))
        event.pack_into(blob, ctrl, 1, 29, 1, 0, 0)
        with self.assertRaisesRegex(ValueError, "quiescent"):
            analyze(blob)
        event.pack_into(blob, ctrl, 30, 29, 0, 0, 0)
        with self.assertRaisesRegex(ValueError, "queue index"):
            analyze(blob)
        event.pack_into(blob, ctrl, 29, 29, 2, 0, 0)
        with self.assertRaisesRegex(ValueError, "full flag"):
            analyze(blob)
        event.pack_into(blob, ctrl, 29, 29, 0, 0, 0)
        u32.pack_into(blob, slot15, 770)
        with self.assertRaisesRegex(ValueError, "length 770"):
            analyze(blob)
        u32.pack_into(blob, 4, 16)
        with self.assertRaisesRegex(ValueError, "queue index"):
            analyze(blob)
        for broken in (blob[:-1], blob + b"\0"):
            with self.assertRaisesRegex(ValueError, "exactly"):
                analyze(broken)

    def test_regular_file_size(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError, "regular"):
                ipc["read_image"](d)
            fixture = Path(d) / "ipc.bin"
            fixture.write_bytes(b"\0")
            with self.assertRaisesRegex(ValueError, "regular"):
                ipc["read_image"](fixture)
            payload = bytes(ipc["IPC_BYTES"])
            fixture.write_bytes(payload)
            self.assertEqual(ipc["read_image"](fixture), payload)


if __name__ == "__main__":
    unittest.main()
