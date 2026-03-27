#!/usr/bin/env python3
"""Unit tests for collect_hru_files.py parser and reconciliation logic."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "data_processing" / "collect_hru_files.py"

spec = importlib.util.spec_from_file_location("collect_hru_files", MODULE_PATH)
if spec is None or spec.loader is None:
    raise RuntimeError("Unable to load collect_hru_files module")

mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)


class TestArtifactParsing(unittest.TestCase):
    def test_observed_filename_pattern(self):
        p = Path("xdcr_DM4427_028844_05Jun2024113639.pdf")
        parsed = mod.parse_artifact_filename(p)
        self.assertEqual(parsed.parse_status, "parsed")
        self.assertEqual(parsed.lot, "M4427")
        self.assertEqual(parsed.sn6, "028844")
        self.assertEqual(parsed.extension, ".pdf")
        self.assertEqual(parsed.timestamp_token, "05Jun2024113639")
        self.assertIsNotNone(parsed.timestamp_iso)

    def test_tolerant_ordering_pattern(self):
        p = Path("xdcr_028844_M4427_20240605113639_extra.mat")
        parsed = mod.parse_artifact_filename(p)
        self.assertEqual(parsed.parse_status, "parsed")
        self.assertEqual(parsed.lot, "M4427")
        self.assertEqual(parsed.sn6, "028844")
        self.assertEqual(parsed.extension, ".mat")
        self.assertEqual(parsed.timestamp_token, "20240605113639")

    def test_unparsed_when_missing_tokens(self):
        p = Path("xdcr_badfile.pdf")
        parsed = mod.parse_artifact_filename(p)
        self.assertEqual(parsed.parse_status, "unparsed")
        self.assertTrue("missing" in parsed.parse_error)


class TestReconciliation(unittest.TestCase):
    def test_compiled_aggregate_multi_test(self):
        df = pd.DataFrame(
            {
                "lot": ["M4831", "M4831", "M4831", "M4835"],
                "sn6": ["038175", "038175", "038176", "038200"],
                "test_time": pd.to_datetime(
                    [
                        "2026-02-01 10:00:00",
                        "2026-02-02 10:00:00",
                        "2026-02-01 12:00:00",
                        "2026-02-03 09:00:00",
                    ]
                ),
            }
        )

        agg = mod.build_compiled_aggregate(df)
        row = agg[(agg["lot"] == "M4831") & (agg["sn6"] == "038175")].iloc[0]
        self.assertEqual(int(row["distinct_test_time_count"]), 2)
        self.assertEqual(str(row["earliest_test_time"]), "2026-02-01 10:00:00")
        self.assertEqual(str(row["latest_test_time"]), "2026-02-02 10:00:00")


if __name__ == "__main__":
    unittest.main()
