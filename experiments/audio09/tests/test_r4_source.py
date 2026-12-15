"""Consistency checks for the opt-in kernel patch and firmware manifest."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class Test(unittest.TestCase):
    def test_staging_digests_match_manifest(self):
        patch = (ROOT / '09-a51-abox-preflight.patch').read_text()
        images = dict(line.split()[::-1]
                      for line in (ROOT / 'FIRMWARE-IMAGES.sha256').read_text().splitlines())
        for kind in ('sram', 'dram'):
            section = patch.split(f'{kind}_digest[SHA256_DIGEST_SIZE] = {{', 1)[1]
            section = section.split('};', 1)[0]
            values = re.findall(r'0x([0-9a-f]{2})', section)
            self.assertEqual(len(values), 32)
            self.assertEqual(''.join(values), images[f'{kind}-offline.bin'])

    def test_input_guard_precedes_mmio(self):
        patch = (ROOT / '09-a51-abox-preflight.patch').read_text()
        clock = patch.split('static int a51_clock_probe(', 1)[1]
        self.assertLess(clock.index('preflight_inputs('), clock.index('stable_guard('))
        self.assertLess(clock.index('preflight_inputs('), clock.index('map_block('))
        self.assertLess(clock.index('preflight_inputs('), clock.index('exercise_bus('))
        self.assertIn('regmap_update_bits(pmu, CPU_CFG, CPU_PWR, 0)', patch)
        self.assertNotIn('regmap_update_bits(pmu, CPU_CFG, CPU_PWR, CPU_PWR)', patch)

if __name__ == '__main__':
    unittest.main()
