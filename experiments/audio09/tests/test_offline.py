import sys
import tempfile
from pathlib import Path
import unittest
import struct
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import firmware09 as f
import ipc09 as i

class Test(unittest.TestCase):
    def test_complete_and_compose(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'stock'; root.mkdir()
            for n in f.FILES:
                (root / n).write_bytes(n.encode())
            r = f.inventory([root]); self.assertTrue(r['ready_for_offline_assembly'])
            out = Path(tmp) / 'assembled'; f.stage(r, out)
            s = (out / 'sram-offline.bin').read_bytes(); d = (out / 'dram-offline.bin').read_bytes()
            self.assertEqual(len(s), f.SRAM_SIZE); self.assertEqual(len(d), f.DRAM_SIZE)
            self.assertEqual(s[f.BOOTARGS_OFFSET:f.BOOTARGS_OFFSET+len(f.BOOTARGS)], f.BOOTARGS)
            for name, offset in f.EXTRAS.items(): self.assertEqual(d[offset:offset+len(name)], name.encode())
    def test_missing_conflict_overlap_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); self.assertFalse(f.inventory([root])['ready_for_offline_assembly'])
            for n in f.FILES: (root / n).write_bytes(b'1')
            sub = root / 'x'; sub.mkdir(); (sub / 'rtdsp.bin').write_bytes(b'2')
            self.assertIn('conflicting candidates: rtdsp.bin', f.inventory([root])['errors'])
            (sub / 'rtdsp.bin').unlink()
            (root / 'rtdsp.bin').write_bytes(b'0' * (0x582000 - 0x502000 + 1))
            self.assertTrue(any('extra overlap' in x for x in f.inventory([root])['errors']))
            (root / 'calliope_sram.bin').write_bytes(b'0' * (f.SRAM_SIZE + 1))
            self.assertTrue(any('invalid size' in x for x in f.inventory([root])['errors']))
    def test_optional_and_primary_overlaps(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'stock'; root.mkdir()
            for n in f.FILES.keys() - f.OPTIONAL:
                (root / n).write_bytes(b'x')
            r = f.inventory([root]); self.assertTrue(r['ready_for_offline_assembly'])
            self.assertEqual(r['warnings'], ['optional firmware absent: APTV_AUDIO_SLSI.bin'])
            out = Path(tmp) / 'assembled'; f.stage(r, out)
            self.assertFalse((out / 'raw' / 'APTV_AUDIO_SLSI.bin').exists())
            self.assertEqual((out / 'dram-offline.bin').read_bytes()[0x4fac00:0x502000], bytes(0x7400))
            (root / 'calliope_sram.bin').write_bytes(bytes(0x22001))
            self.assertIn('primary SRAM overlaps IPC/bootargs region', f.inventory([root])['errors'])
            (root / 'calliope_sram.bin').write_bytes(b'x')
            (root / 'calliope_dram.bin').write_bytes(bytes(0x502001))
            self.assertIn('primary DRAM overlaps extra firmware', f.inventory([root])['errors'])
            (root / 'calliope_dram.bin').unlink()
            self.assertFalse(f.inventory([root])['ready_for_offline_assembly'])
    def test_ipc(self):
        payload = i.encode_system(3, param3=0x41424344)
        self.assertEqual(len(payload), 764)
        r = i.decode_system(payload + struct.pack('<I',1))
        self.assertEqual(r['version'], 'ABCD'); self.assertTrue(r['boot_done']); self.assertEqual(r['ack'],1)
        with self.assertRaises(ValueError): i.decode_system(payload)
        with self.assertRaises(ValueError): i.decode_system(bytes(768))

if __name__ == '__main__': unittest.main()
