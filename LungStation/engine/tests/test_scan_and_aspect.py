"""Regression tests for scan depth, junk filenames, oblique stacks and MPR aspect.

Run from ``engine/``:

    python -m unittest discover -s tests -v

All fixtures are synthetic — no real data or network.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pydicom
from pydicom.dataset import Dataset, FileDataset, FileMetaDataset
from pydicom.uid import CTImageStorage, ExplicitVRLittleEndian, generate_uid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from faceatlas import dcm  # noqa: E402
from faceatlas.mpr import MPRView  # noqa: E402
from faceatlas.volume import Volume, VolumeStats, fit_size  # noqa: E402

ROWS = COLS = 8


# --------------------------------------------------------------------------- helpers
def _file_meta(sop_class=CTImageStorage):
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = sop_class
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    meta.ImplementationClassUID = generate_uid()
    return meta


def _base(sop_class=CTImageStorage):
    ds = FileDataset("", {}, file_meta=_file_meta(sop_class), preamble=b"\0" * 128)
    ds.SOPClassUID = sop_class
    ds.SOPInstanceUID = ds.file_meta.MediaStorageSOPInstanceUID
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = "MONOCHROME2"
    ds.BitsAllocated = 16
    ds.BitsStored = 16
    ds.HighBit = 15
    ds.PixelRepresentation = 0
    ds.RescaleSlope = 1
    ds.RescaleIntercept = -1024
    return ds


def _series_uid_for(folder):
    """One UID per folder: a real DICOM series shares it across its slices."""
    return generate_uid(entropy_srcs=[os.path.abspath(folder)])


def _slice(folder, name, position, iop=(1, 0, 0, 0, 1, 0), value=100, spacing=1.5,
           series_uid=None):
    ds = _base()
    ds.Modality = "CT"
    ds.SeriesInstanceUID = series_uid or _series_uid_for(folder)
    ds.Rows, ds.Columns = ROWS, COLS
    ds.PixelSpacing = [spacing, spacing]
    ds.SliceThickness = 2.0
    ds.ImageOrientationPatient = list(iop)
    ds.ImagePositionPatient = [float(v) for v in position]
    ds.InstanceNumber = 1
    ds.PixelData = np.full((ROWS, COLS), value, dtype=np.uint16).tobytes()
    ds.save_as(os.path.join(folder, name), enforce_file_format=True)
    return os.path.join(folder, name)


def _sagittal_series(folder, n=4, step=2.0):
    """Stack advancing along X: the old z-only logic read spacing as 0."""
    iop = (0, 1, 0, 0, 0, -1)          # normal = (-1, 0, 0)
    for i in range(n):
        _slice(folder, f"IM{i:04d}.dcm", (i * step, 0.0, 0.0), iop=iop, value=100 + i)


# ----------------------------------------------------------------------------- tests
class ScanDepthTest(unittest.TestCase):
    """KI-003: PACS media exports nest series 5-7 levels deep."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="fa_depth_")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_deeply_nested_series_is_found(self):
        deep = os.path.join(self.root, "patient", "study", "1", "DEMOA001", "DEMOB002")
        os.makedirs(deep)
        for i in range(3):
            _slice(deep, f"I{i:07d}", (0.0, 0.0, i * 2.0))

        self.assertEqual(len(dcm.find_cases(self.root)), 1)

    def test_default_depth_reaches_five_levels(self):
        self.assertGreaterEqual(dcm.SCAN_DEPTH, 5)

    def test_explicit_shallow_depth_still_prunes(self):
        deep = os.path.join(self.root, "a", "b", "c", "d")
        os.makedirs(deep)
        _slice(deep, "IM0000.dcm", (0.0, 0.0, 0.0))
        self.assertEqual(len(dcm.find_cases(self.root, max_depth=3)), 0)

    def test_series_below_a_series_folder_is_not_lost(self):
        """A folder holding a few loose slices must not hide its sub-series."""
        parent = os.path.join(self.root, "series")
        child = os.path.join(parent, "more")
        os.makedirs(child)
        for i in range(2):
            _slice(parent, f"A{i}.dcm", (0.0, 0.0, i * 2.0))
        for i in range(3):
            _slice(child, f"B{i}.dcm", (0.0, 0.0, i * 2.0))
        self.assertEqual(len(dcm.find_cases(self.root)), 2)


class JunkFileNameTest(unittest.TestCase):
    """Media bookkeeping files are extension-less but never slices."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="fa_junk_")
        self.folder = os.path.join(self.root, "series")
        os.makedirs(self.folder)
        for i in range(4):
            _slice(self.folder, f"I{i:07d}", (0.0, 0.0, i * 2.0))
        for name in ("VERSION", "LOCKFILE"):
            with open(os.path.join(self.folder, name), "wb") as fh:
                fh.write(b"<xml/>" if name == "VERSION" else b"")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_junk_is_not_a_slice(self):
        names = [os.path.basename(p) for p in dcm._series_files(self.folder)]
        self.assertNotIn("VERSION", names)
        self.assertNotIn("LOCKFILE", names)
        self.assertEqual(len(names), 4)

    def test_slice_count_is_not_inflated(self):
        info = dcm.read_case_header(self.folder)
        self.assertEqual(info.dims[0], 4)
        self.assertEqual(info.files, 4)


class ObliqueStackTest(unittest.TestCase):
    """KI-004: position must be projected on the plane normal, not read off z."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="fa_oblique_")
        self.folder = os.path.join(self.root, "sag")
        os.makedirs(self.folder)
        _sagittal_series(self.folder, n=4, step=2.0)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_spacing_is_not_zero(self):
        info = dcm.read_case_header(self.folder)
        self.assertAlmostEqual(info.spacing[2], 2.0, places=4)

    def test_volume_is_reformatted_to_world_axes(self):
        """A sagittal stack must come back as an isotropic, world-aligned grid.

        Stacking it along z would leave the patient's superior-inferior axis on
        the volume's x axis — which is what made VR look rotated for the
        non-axial series in the test fixture.
        """
        info = dcm.read_case_header(self.folder)
        vol = dcm.build_display_volume(info, max_dim=1400)
        sx, sy, sz = vol.spacing
        self.assertAlmostEqual(sx, sy, places=4)
        self.assertAlmostEqual(sy, sz, places=4)
        # physical extent: 4 slices * 2 mm along x, 8 * 1.5 mm along y and z
        wx, wy, wz = vol.size_mm()
        self.assertAlmostEqual(wx, 6.0, delta=2.0)
        self.assertAlmostEqual(wy, 12.0, delta=2.0)
        self.assertAlmostEqual(wz, 12.0, delta=2.0)

    def test_axial_stack_is_not_reformatted(self):
        folder = os.path.join(self.root, "ax")
        os.makedirs(folder)
        for i in range(4):
            _slice(folder, f"IM{i:04d}.dcm", (0.0, 0.0, i * 2.0))
        info = dcm.read_case_header(folder)
        vol = dcm.build_display_volume(info, max_dim=1400)
        self.assertEqual(vol.data.shape, (4, ROWS, COLS))
        self.assertAlmostEqual(vol.spacing[2], 2.0, places=4)

    def test_spacing_between_slices_wins_when_positions_are_missing(self):
        folder = os.path.join(self.root, "no_pos")
        os.makedirs(folder)
        for i in range(3):
            ds = _base()
            ds.Rows, ds.Columns = ROWS, COLS
            ds.PixelSpacing = [1.0, 1.0]
            ds.SliceThickness = 5.0
            ds.SpacingBetweenSlices = 5.5
            ds.PixelData = np.zeros((ROWS, COLS), dtype=np.uint16).tobytes()
            ds.save_as(os.path.join(folder, f"IM{i}.dcm"), enforce_file_format=True)
        info = dcm.read_case_header(folder)
        self.assertAlmostEqual(info.spacing[2], 5.5, places=4)


class PacsUidFileNameTest(unittest.TestCase):
    """KI-006: PACS names each slice after its SOP instance UID.

    ``2.25.100000000000000000000001`` has a dot, so the old
    "no dot = slice, otherwise only .dcm/.dicom/.ima" rule dropped every file in
    the series and the sample list stayed empty.
    """

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="fa_uid_")
        self.folder = os.path.join(self.root, "series")
        os.makedirs(self.folder)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_uid_style_names_are_slices(self):
        self.assertTrue(dcm._is_dicom_name("2.25.100000000000000000000001"))
        self.assertTrue(dcm._is_dicom_name("1.2.840.10008.5.1.4.1.1.2"))

    def test_other_names_are_rejected(self):
        for name in ("info", "DICOMDIR", "VERSION", "report.pdf", "dose.xlsx",
                     "IM0001", ".hidden"):
            with self.subTest(name=name):
                self.assertEqual(dcm._is_dicom_name(name), name == "IM0001")

    def test_series_with_uid_names_is_found(self):
        for i in range(4):
            _slice(self.folder, f"2.25.17.2.{i}", (0.0, 0.0, i * 2.0))
        with open(os.path.join(self.folder, "info"), "w", encoding="utf-8") as fh:
            fh.write('<?xml version="1.0"?><SeriesModel/>')       # PACS side-car

        cases = dcm.find_cases(self.root)
        self.assertEqual(len(cases), 1, "UID-named series must be visible")
        self.assertEqual(cases[0].files, 4, "the info side-car is not a slice")
        self.assertEqual(cases[0].dims[0], 4)
        self.assertAlmostEqual(cases[0].spacing[2], 2.0, places=4)

    def test_unknown_names_fall_back_to_file_content(self):
        # the name says "definitely not a slice", the bytes say otherwise
        for i in range(3):
            _slice(self.folder, f"slice_{i:03d}.png", (0.0, 0.0, i * 2.0))
        self.assertFalse(dcm._is_dicom_name("slice_000.png"))
        self.assertEqual(len(dcm._series_files(self.folder)), 3, "content fallback")
        cases = dcm.find_cases(self.root)
        self.assertEqual(len(cases), 1)
        self.assertEqual(cases[0].files, 3)

    def test_unjudgeable_extension_is_tried_by_name(self):
        # an extension we know nothing about must be tried, not skipped
        for i in range(3):
            _slice(self.folder, f"scan_{i:03d}.part", (0.0, 0.0, i * 2.0))
        self.assertTrue(dcm._is_dicom_name("scan_000.part"))
        cases = dcm.find_cases(self.root)
        self.assertEqual(len(cases), 1)
        self.assertEqual(cases[0].files, 3)

    def test_opaque_folder_names_are_detected(self):
        # so the list shows the SeriesDescription instead of a UID
        self.assertTrue(dcm._looks_like_folder_hash("2.25.17.1.2026"))
        self.assertTrue(dcm._looks_like_folder_hash("DEMOA001"))
        self.assertFalse(dcm._looks_like_folder_hash("样本2-下面部"))


class SeriesGroupingTest(unittest.TestCase):
    """One folder may hold several SeriesInstanceUIDs (a group of sub-series)."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="fa_groups_")
        self.folder = os.path.join(self.root, "series")
        os.makedirs(self.folder)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_two_series_in_one_folder_are_split(self):
        for i in range(3):
            _slice(self.folder, f"A{i}.dcm", (0.0, 0.0, i * 2.0), series_uid="1.2.3.1")
        for i in range(4):
            _slice(self.folder, f"B{i}.dcm", (0.0, 0.0, i * 2.0), value=200, series_uid="1.2.3.2")
        cases = dcm.find_cases(self.root)
        self.assertEqual(len(cases), 2)
        self.assertEqual(sorted(c.files for c in cases), [3, 4])
        self.assertEqual(len({c.id for c in cases}), 2, "ids must not collide inside one folder")

    def test_one_series_is_not_split(self):
        for i in range(4):
            _slice(self.folder, f"IM{i}.dcm", (0.0, 0.0, i * 2.0))
        self.assertEqual(len(dcm.find_cases(self.root)), 1)


class ColourObjectTest(unittest.TestCase):
    """KI-006: PACS writes colour objects (dose reports) next to the series.

    They carry Rows/Columns, so they passed the old image test; loading one
    raised ``could not broadcast (620,620,3) into (620,620)``.
    """

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="fa_colour_")
        self.folder = os.path.join(self.root, "series")
        os.makedirs(self.folder)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _rgb(self, name):
        ds = _base()
        ds.Rows, ds.Columns = ROWS, COLS
        ds.SamplesPerPixel = 3
        ds.PhotometricInterpretation = "RGB"
        ds.PlanarConfiguration = 0
        ds.BitsAllocated = 8
        ds.BitsStored = 8
        ds.HighBit = 7
        ds.PixelRepresentation = 0
        ds.PixelData = np.zeros((ROWS, COLS, 3), dtype=np.uint8).tobytes()
        ds.save_as(os.path.join(self.folder, name), enforce_file_format=True)

    def test_colour_object_is_not_a_slice(self):
        self._rgb("dose.dcm")
        ds = pydicom.dcmread(os.path.join(self.folder, "dose.dcm"), stop_before_pixels=True, force=True)
        self.assertFalse(dcm._is_image_dataset(ds))

    def test_colour_only_folder_becomes_a_flat_image_case(self):
        self._rgb("dose.dcm")
        cases = dcm.find_cases(self.root)
        self.assertEqual(len(cases), 1)
        self.assertEqual(cases[0].kind, "image")
        self.assertEqual(cases[0].name, "Dose Report" if getattr(cases[0], "series", "") else cases[0].name)
        self.assertEqual(cases[0].dims[0], 1)
        vol = dcm.build_display_volume(cases[0], max_dim=1400)
        self.assertEqual(vol.data.shape, (1, ROWS, COLS))

    def test_colour_object_next_to_slices_is_skipped_on_load(self):
        for i in range(3):
            _slice(self.folder, f"IM{i:04d}.dcm", (0.0, 0.0, i * 2.0))
        self._rgb("dose.dcm")

        cases = dcm.find_cases(self.root)
        self.assertEqual(len(cases), 1)
        vol = dcm.build_display_volume(cases[0], max_dim=1400)   # used to raise
        self.assertEqual(vol.data.shape, (3, ROWS, COLS))


class RenderSizeTest(unittest.TestCase):
    """KI-008: clamping a render size must not change its aspect ratio."""

    def test_fit_size_keeps_the_aspect_ratio(self):
        for (w, h) in ((900, 700), (2560, 1440), (3440, 1440), (3840, 2160), (1200, 2400)):
            with self.subTest(size=(w, h)):
                fw, fh = fit_size(w, h, 2400)
                self.assertLessEqual(max(fw, fh), 2400)
                self.assertAlmostEqual(fw / fh, w / h, places=2)

    def test_small_requests_pass_through(self):
        self.assertEqual(fit_size(900, 700, 2400), (900, 700))
        self.assertEqual(fit_size(1200, 2400, 2400), (1200, 2400))

    def test_extreme_aspect_is_not_squashed(self):
        fw, fh = fit_size(5000, 300, 2400)
        self.assertAlmostEqual(fw / fh, 5000 / 300, places=2)


class MprAspectTest(unittest.TestCase):
    """KI-005: coronal/sagittal rows must be scaled by slice spacing."""

    def setUp(self):
        self.vol = Volume(np.zeros((10, 20, 20), dtype=np.int16),
                          (0.5, 0.5, 3.0), (0.0, 0.0, 0.0), VolumeStats())
        self.view = MPRView()
        self.wl = {"center": 0.0, "width": 100.0}
        self.cross = {"x": 5, "y": 5, "z": 5}

    def _meta(self, axis):
        _data, meta = self.view.render(self.vol, axis, 400, 400, self.wl,
                                       self.cross, show_crosshair=False)
        return meta

    def test_coronal_uses_anisotropic_scale(self):
        meta = self._meta("coronal")
        self.assertAlmostEqual(meta["scale_y"] / meta["scale_x"], 3.0 / 0.5, places=4)

    def test_sagittal_uses_anisotropic_scale(self):
        meta = self._meta("sagittal")
        self.assertAlmostEqual(meta["scale_y"] / meta["scale_x"], 3.0 / 0.5, places=4)

    def test_axial_stays_isotropic(self):
        meta = self._meta("axial")
        self.assertAlmostEqual(meta["scale_x"], meta["scale_y"], places=6)

    def test_zero_spacing_does_not_divide_by_zero(self):
        vol = Volume(np.zeros((4, 8, 8), dtype=np.int16),
                     (0.5, 0.5, 0.0), (0.0, 0.0, 0.0), VolumeStats())
        data, meta = self.view.render(vol, "coronal", 200, 200, self.wl,
                                      {"x": 4, "y": 4, "z": 2}, show_crosshair=True)
        self.assertTrue(data)
        self.assertGreater(meta["scale_y"], 0)

    def test_pixel_spacing_for_matches_axis_mapping(self):
        self.assertEqual(self.vol.pixel_spacing_for("axial"), (0.5, 0.5))
        self.assertEqual(self.vol.pixel_spacing_for("coronal"), (3.0, 0.5))
        self.assertEqual(self.vol.pixel_spacing_for("sagittal"), (3.0, 0.5))


if __name__ == "__main__":
    unittest.main(verbosity=2)
