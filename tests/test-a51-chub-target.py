#!/usr/bin/env python3
import contextlib
import io
from pathlib import Path
import runpy
import tempfile
import unittest

M = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/check-a51-chub-target.py"))


class SnapshotTest(unittest.TestCase):
    def test_masked_and_malformed(self):
        data = "00000000-00000000 : masked\nzz junk\n000f-000e : reversed"
        self.assertEqual(M["iomem_ranges"](data), [])

    def test_overlap_and_exact_range(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            M["report_iomem"]("  119801ff-11980200 : boundary\n11200000-1123ffff : SRAM")
        self.assertIn("overlap: 119801ff-11980200 boundary", out.getvalue())
        self.assertIn("overlap: 11200000-1123ffff SRAM", out.getvalue())
        self.assertEqual(out.getvalue().count("No overlap visible"), 4)

    def test_dt_detects_compatible_token_not_substring(self):
        with tempfile.TemporaryDirectory() as temp:
            tree = Path(temp)
            node = tree / "soc" / "contexthub"
            node.mkdir(parents=True)
            prop = node / "compatible"
            prop.write_bytes(b"vendor,x\0samsung,exynos-nanohub-extra\0")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                M["report_dt"](tree)
            self.assertIn("no vendor-compatible CHUB node", out.getvalue())
            prop.write_bytes(b"vendor,x\0samsung,exynos-nanohub\0")
            (node / "status").write_bytes(b"disabled\0")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                M["report_dt"](tree)
            self.assertIn("/soc/contexthub status=disabled", out.getvalue())

    def test_irq_matches_names_only(self):
        self.assertTrue(M["CHUB_IRQ"].search("123: 0 2 GICv3 71 Level exynos-nanohub"))
        self.assertIsNone(M["CHUB_IRQ"].search("39: 0 2 GICv3 39 Level dwc3"))

    def test_only_cached_cmgp_counts(self):
        with tempfile.TemporaryDirectory() as temp:
            tree = Path(temp)
            clock = tree / "mux_cmgp_i2c"
            clock.mkdir()
            (clock / "clk_prepare_count").write_text("2\n")
            (clock / "clk_rate").write_text("1230000\n")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                M["report_cmgp_counts"](tree)
            self.assertIn("prepare=2, enable=unavailable", out.getvalue())
            self.assertNotIn("1230000", out.getvalue())


if __name__ == "__main__":
    unittest.main()
