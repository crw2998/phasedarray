#!/usr/bin/env python3
"""Negative cases for the supplier-mapped JLC candidate audit."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import audit_board
import build_jlc_placement_candidate as candidate


class PlacementCandidateAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((ROOT / "review/jlc-placement/supplier-mappings.json").read_text())
        cls.controller_cfg = candidate.BOARDS["controller"]
        cls.controller_bom = candidate.read_bom(cls.controller_cfg)
        cls.controller_fps = candidate.footprint_map(audit_board.parse(cls.controller_cfg["board"]))

    def test_altered_supplier_part_code_is_rejected(self):
        entry = self.data["reference_mappings"]["U5"]
        item = dict(self.controller_bom["U5"])
        item["LCSC Part #"] = "C0000000"
        with self.assertRaisesRegex(ValueError, "supplier code changed"):
            candidate.validate_mapping_identity("U5", entry, self.controller_fps["U5"],
                                                item, self.controller_cfg)

    def test_changed_cad_library_footprint_is_rejected(self):
        entry = self.data["reference_mappings"]["U5"]
        item = self.controller_bom["U5"]
        changed_fp = copy.deepcopy(self.controller_fps["U5"])
        changed_fp[1] = "RF_Module:Different_Module"
        with self.assertRaisesRegex(ValueError, "CAD library footprint changed"):
            candidate.validate_mapping_identity("U5", entry, changed_fp, item, self.controller_cfg)

    def test_missing_mapping_for_an_ic_is_rejected(self):
        fp = self.controller_fps["U5"]
        item = {"Footprint": fp[1], "Manufacturer Part Number": "ESP32-S3-WROOM-1"}
        with self.assertRaisesRegex(ValueError, "not an approved passive footprint"):
            candidate.require_known_nonpolar_passive("U5", fp, item, self.controller_cfg)

    def test_stale_cad_pad_geometry_is_rejected(self):
        entry = self.data["reference_mappings"]["U5"]
        changed_fp = copy.deepcopy(self.controller_fps["U5"])
        pin1 = next(p for p in audit_board.children(changed_fp, "pad") if p[1] == "1")
        at = audit_board.child(pin1, "at")
        at[1] = str(float(at[1]) + 0.1)
        with self.assertRaisesRegex(ValueError, "fit translation changed|fit RMS changed"):
            candidate.fit_check(entry, changed_fp)

    def test_all_numbered_pad_fits_remain_current(self):
        for ref, entry in self.data["reference_mappings"].items():
            if not entry.get("matched_pins"):
                continue
            fps = self.controller_fps if entry["board"] == "controller" else candidate.footprint_map(
                audit_board.parse(candidate.BOARDS["module"]["board"]))
            self.assertIsNotNone(candidate.fit_check(entry, fps[ref]), ref)

    def test_j1_local_to_board_origin_translation(self):
        local = candidate.rotate_kicad(0.00003175, -1.195913, 180)
        self.assertAlmostEqual(local[0], -0.00003175, places=8)
        self.assertAlmostEqual(3.19 + local[1], 4.385913, places=6)

    def test_unverified_candidate_cannot_be_marked_order_ready(self):
        manifest = json.loads((ROOT / "review/jlc-placement/candidate/candidate-manifest.json").read_text())
        self.assertFalse(manifest["ready_for_order"])
        self.assertEqual(manifest["status"], "BLOCKED_PENDING_JLC_DFM_PLACEMENT_PREVIEW")
        self.assertTrue(manifest["unresolved_pin1_previews"])
        self.assertTrue(manifest["unresolved_body_alignment_previews"])


if __name__ == "__main__":
    unittest.main()
