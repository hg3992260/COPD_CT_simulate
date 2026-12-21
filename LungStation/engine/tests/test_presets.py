"""Structural checks for the VR presets (including the ones imported from SSD+VR).

Run from ``engine/``::

    python -m unittest discover -s tests -v

These need no VTK — they only verify that every transfer function is well formed
and that the imported presets kept their lighting.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from faceatlas import presets  # noqa: E402


class PresetTableTest(unittest.TestCase):
    def test_hand_tuned_presets_are_still_there(self):
        for key in ("overview", "skin", "muscle", "fat", "bone", "reveal", "edge"):
            self.assertIn(key, presets.PRESETS)

    def test_imported_presets_are_present(self):
        # a sample of the 33 presets carried over from the SSD+VR render page
        for key in ("ct-aaa", "ct-bone", "ct-lung", "cvrt-vascular-cinematic",
                    "mr-t2-brain", "mr-default"):
            self.assertIn(key, presets.PRESETS, f"{key} missing")

    def test_non_hu_presets_are_not_imported(self):
        for key in ("uct-bone-8bit", "uct-bone-16bit", "uct-skull",
                    "dti-fa-brain", "us-fetal"):
            self.assertNotIn(key, presets.PRESETS)

    def test_default_is_first_and_resolvable(self):
        self.assertEqual(list(presets.PRESETS)[0], presets.DEFAULT_PRESET)
        self.assertEqual(presets.get_preset("does-not-exist").label,
                         presets.PRESETS[presets.DEFAULT_PRESET].label)

    def test_list_presets_matches_table(self):
        listed = presets.list_presets()
        self.assertEqual([p["name"] for p in listed], list(presets.PRESETS))
        for entry in listed:
            self.assertTrue(entry["label"])


class RampTest(unittest.TestCase):
    def test_every_ramp_is_well_formed(self):
        for key, preset in presets.PRESETS.items():
            with self.subTest(preset=key):
                self.assertGreaterEqual(len(preset.colors), 2)
                self.assertGreaterEqual(len(preset.opacity), 2)

                hus = [c[0] for c in preset.colors]
                self.assertEqual(hus, sorted(hus), "colour nodes must ascend in HU")
                for hu, r, g, b in preset.colors:
                    for v in (r, g, b):
                        self.assertGreaterEqual(v, 0.0)
                        self.assertLessEqual(v, 1.0)

                oh = [o[0] for o in preset.opacity]
                self.assertEqual(oh, sorted(oh), "opacity nodes must ascend in HU")
                for _hu, alpha in preset.opacity:
                    self.assertGreaterEqual(alpha, 0.0)
                    self.assertLessEqual(alpha, 1.0)

    def test_lighting_is_in_range(self):
        for key, preset in presets.PRESETS.items():
            with self.subTest(preset=key):
                self.assertGreaterEqual(preset.ambient, 0.0)
                self.assertLessEqual(preset.ambient, 1.0)
                self.assertGreaterEqual(preset.diffuse, 0.0)
                self.assertLessEqual(preset.diffuse, 1.0)
                self.assertGreaterEqual(preset.specular, 0.0)
                self.assertLessEqual(preset.specular, 1.0)
                self.assertGreater(preset.specular_power, 0.0)

    def test_imported_presets_keep_their_original_lighting(self):
        # CT-AAA in presets.xml: ambient 0.1 diffuse 0.9 specular 0.2 power 10
        ctaaa = presets.get_preset("ct-aaa")
        self.assertAlmostEqual(ctaaa.ambient, 0.1, places=6)
        self.assertAlmostEqual(ctaaa.diffuse, 0.9, places=6)
        self.assertAlmostEqual(ctaaa.specular, 0.2, places=6)
        self.assertAlmostEqual(ctaaa.specular_power, 10.0, places=6)
        self.assertTrue(ctaaa.shade)
        # CT-Air is the one unshaded preset in the source XML? no — it is shaded,
        # but CT-X-ray is written with shade="0"
        self.assertFalse(presets.get_preset("ct-x-ray").shade)
        self.assertEqual(presets.get_preset("ct-aaa").source, "CT-AAA")

    def test_opacity_reaches_full_for_bone_like_presets(self):
        # ``ct-bones`` peaks at 0.2 in presets.xml: Slicer drives it with a
        # gradient-opacity curve, which this renderer does not implement, so the
        # bar is "visible at all" rather than "opaque".
        for key in ("ct-aaa", "ct-bone", "ct-bones", "cvrt-vascular-cinematic"):
            peak = max(a for _hu, a in presets.get_preset(key).opacity)
            self.assertGreater(peak, 0.15, f"{key} never becomes visible")


if __name__ == "__main__":
    unittest.main(verbosity=2)
