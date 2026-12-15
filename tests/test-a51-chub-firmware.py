#!/usr/bin/env python3
"""Exercise the CHUB preflight with synthetic data, not firmware binaries."""

import importlib.util
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/check-a51-chub-firmware.py"
SPEC = importlib.util.spec_from_file_location("chub_firmware", SCRIPT)
CHUB = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHUB)


def boot_map():
    blob = bytearray(1008)
    CHUB.MAP.pack_into(
        blob, CHUB.MAP_OFFSET, b"Nanohub OS", CHUB.IPC_VERSION,
        0, 0x1000, 0x1000, 0x29400, 0x29400, 0x30000,
        0x30000, 0x40000, 0x3F000, 0x40000, 0, 0x40000, 0, 0, 0,
    )
    return blob


class TestFirmwarePreflight(unittest.TestCase):
    def test_valid_map(self):
        abi, layout = CHUB.parse_layout(boot_map(), 163476)
        self.assertEqual(abi, 181024)
        self.assertEqual(layout["ipc"], (0x29400, 0x30000))

    def test_short_map(self):
        with self.assertRaisesRegex(ValueError, "truncated"):
            CHUB.parse_layout(boot_map()[:300], 163476)

    def test_wrong_version(self):
        blob = boot_map()
        struct.pack_into("<I", blob, CHUB.MAP_OFFSET + 16, 0)
        with self.assertRaisesRegex(ValueError, "version"):
            CHUB.parse_layout(blob, 163476)

    def test_rejects_outside_sram(self):
        blob = boot_map()
        struct.pack_into("<I", blob, CHUB.MAP_OFFSET + 16 + 12 * 4, 0x50000)
        with self.assertRaisesRegex(ValueError, "bounds"):
            CHUB.parse_layout(blob, 163476)

    def test_rejects_overlapping_regions(self):
        blob = boot_map()
        struct.pack_into("<I", blob, CHUB.MAP_OFFSET + 16 + 5 * 4, 0x293FC)
        with self.assertRaisesRegex(ValueError, "layout"):
            CHUB.parse_layout(blob, 163476)

    def test_rejects_small_ipc(self):
        blob = boot_map()
        # Retain contiguity but shorten IPC by moving both adjoining endpoints.
        struct.pack_into("<II", blob, CHUB.MAP_OFFSET + 16 + 4 * 4, 0x2A000, 0x2A000)
        with self.assertRaisesRegex(ValueError, "IPC region"):
            CHUB.parse_layout(blob, 163476)

    def test_rejects_oversized_os(self):
        with self.assertRaisesRegex(ValueError, "does not fit"):
            CHUB.parse_layout(boot_map(), 0x28401)

    def test_cli_rejects_missing_or_nonmatching_firmware(self):
        with tempfile.TemporaryDirectory() as d:
            missing = subprocess.run(
                [sys.executable, SCRIPT, d], capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(missing.returncode, 0)
            self.assertIn("preflight failed", missing.stderr)

            (Path(d) / "shub_bl.fw").write_bytes(boot_map())
            wrong_hash = subprocess.run(
                [sys.executable, SCRIPT, d], capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(wrong_hash.returncode, 0)
            self.assertIn("SHA-256 does not match", wrong_hash.stderr)


if __name__ == "__main__":
    unittest.main()
