"""Regression tests for the two DICOM geometry bugs (docs/known-issues.md).

Run from ``engine/``:

    python -m unittest discover -s tests -v

They build tiny synthetic series in a temp directory, so no real data or
network is needed.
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


def _slice(folder, name, z, value=100):
    ds = _base()
    ds.Modality = "CT"
    ds.SeriesInstanceUID = generate_uid(entropy_srcs=[os.path.abspath(folder)])
    ds.Rows, ds.Columns = ROWS, COLS
    ds.PixelSpacing = [1.5, 1.5]
    ds.SliceThickness = 2.0
    ds.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
    ds.ImagePositionPatient = [0.0, 0.0, float(z)]
    ds.InstanceNumber = int(round(z)) + 1
    ds.PixelData = np.full((ROWS, COLS), value, dtype=np.uint16).tobytes()
    ds.save_as(os.path.join(folder, name), enforce_file_format=True)
    return os.path.join(folder, name)


def _non_image(folder, name):
    """A valid DICOM object that carries no image (report, index, …)."""
    ds = _base("1.2.840.10008.1.3.10")
    ds.save_as(os.path.join(folder, name), enforce_file_format=True)
    return os.path.join(folder, name)


def _dicomdir(folder, name="DICOMDIR"):
    return _non_image(folder, name)


def _multiframe(folder, name, positions, b_value=None, instance=1, value=500):
    """Enhanced MR-ish object: N frames inside one file, geometry in groups."""
    ds = _base("1.2.840.10008.5.1.4.1.1.4")
    ds.Modality = "MR"
    ds.SeriesInstanceUID = generate_uid(entropy_srcs=[os.path.abspath(folder)])
    ds.Rows, ds.Columns = ROWS, COLS
    ds.NumberOfFrames = len(positions)
    ds.InstanceNumber = instance

    shared = Dataset()
    measures = Dataset()
    measures.PixelSpacing = [2.0, 2.0]
    measures.SliceThickness = 2.0
    shared.PixelMeasuresSequence = [measures]
    ds.SharedFunctionalGroupsSequence = [shared]

    frames = []
    for z in positions:
        item = Dataset()
        plane = Dataset()
        plane.ImagePositionPatient = [0.0, 0.0, float(z)]
        item.PlanePositionSequence = [plane]
        if b_value is not None:
            mr = Dataset()
            mr.DiffusionBValue = float(b_value)
            item.MRDiffusionSequence = [mr]
        frames.append(item)
    ds.PerFrameFunctionalGroupsSequence = frames

    ds.PixelData = np.full((len(positions), ROWS, COLS), value, dtype=np.uint16).tobytes()
    ds.save_as(os.path.join(folder, name), enforce_file_format=True)
    return os.path.join(folder, name)


# ----------------------------------------------------------------------------- tests
class RobustSpacingTest(unittest.TestCase):
    def test_outlier_position_is_ignored(self):
        # one stray file claiming z=2429 used to stretch the whole volume
        self.assertAlmostEqual(dcm._robust_spacing([0.0, 2.0, 4.0, 6.0, 2429.0]), 2.0)

    def test_uniform_spacing(self):
        self.assertAlmostEqual(dcm._robust_spacing([0.0, 0.5, 1.0, 1.5]), 0.5)

    def test_single_slice_falls_back_to_header(self):
        ds = Dataset()
        ds.SliceThickness = 1.25
        self.assertAlmostEqual(dcm._robust_spacing([0.0], ds), 1.25)


class DicomDirTest(unittest.TestCase):
    """KI-001: a DICOMDIR must not become a slice nor inflate the spacing."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="fa_dicomdir_")
        self.folder = os.path.join(self.root, "series")
        os.makedirs(self.folder)
        for i in range(5):
            _slice(self.folder, f"IM{i:04d}.dcm", z=i * 2.0)
        _dicomdir(self.folder)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_not_listed_as_a_file(self):
        names = [os.path.basename(p) for p in dcm._series_files(self.folder)]
        self.assertNotIn("DICOMDIR", names)
        self.assertEqual(len(names), 5)

    def test_header_reports_true_spacing(self):
        info = dcm.read_case_header(self.folder)
        self.assertIsNotNone(info)
        self.assertEqual(info.dims, (5, ROWS, COLS))
        self.assertAlmostEqual(info.spacing[2], 2.0, places=4)
        self.assertAlmostEqual(info.spacing[0], 1.5, places=4)

    def test_volume_is_not_stretched(self):
        info = dcm.read_case_header(self.folder)
        vol = dcm.build_display_volume(info, max_dim=1400)
        self.assertEqual(vol.data.shape, (5, ROWS, COLS))
        self.assertAlmostEqual(vol.spacing[2], 2.0, places=4)

    def test_find_cases_sees_the_series(self):
        cases = dcm.find_cases(self.root)
        self.assertEqual(len(cases), 1)
        self.assertAlmostEqual(cases[0].spacing[2], 2.0, places=4)

    def test_non_image_object_is_dropped_by_content(self):
        """Even when the name is not literally DICOMDIR."""
        _non_image(self.folder, "REPORT")
        images = dcm._read_image_headers(dcm._series_files(self.folder))
        self.assertEqual(len(images), 5)


class MultiFrameTest(unittest.TestCase):
    """KI-002 B: one file carrying a whole volume must be expanded to slices."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="fa_multiframe_")
        self.folder = os.path.join(self.root, "series")
        os.makedirs(self.folder)
        self.path = _multiframe(self.folder, "volume.dcm", [0.0, 2.0, 4.0, 6.0])

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_geometry_comes_from_functional_groups(self):
        info = dcm.read_case_header(self.folder)
        self.assertIsNotNone(info)
        self.assertEqual(info.dims, (4, ROWS, COLS))
        self.assertAlmostEqual(info.spacing[0], 2.0, places=4)
        self.assertAlmostEqual(info.spacing[2], 2.0, places=4)

    def test_volume_has_one_slice_per_frame(self):
        info = dcm.read_case_header(self.folder)
        vol = dcm.build_display_volume(info, max_dim=1400)
        self.assertEqual(vol.data.shape, (4, ROWS, COLS))
        self.assertAlmostEqual(vol.spacing[2], 2.0, places=4)

    def test_find_cases_accepts_a_single_file_series(self):
        # a multi-frame series may legitimately be a single .dcm
        cases = dcm.find_cases(self.root)
        self.assertEqual(len(cases), 1)


class FourDimensionalTest(unittest.TestCase):
    """KI-002 B: many multi-frame files = 4D; must pick one volume, not merge."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="fa_4d_")
        self.folder = os.path.join(self.root, "series")
        os.makedirs(self.folder)
        zs = [0.0, 2.0, 4.0, 6.0]
        _multiframe(self.folder, "A.dcm", zs, b_value=1000.0, instance=1, value=900)
        _multiframe(self.folder, "B.dcm", zs, b_value=0.0, instance=2, value=500)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_b0_volume_is_chosen(self):
        info = dcm.read_case_header(self.folder)
        vol = dcm.build_display_volume(info, max_dim=1400)
        self.assertEqual(vol.data.shape, (4, ROWS, COLS))
        # b0 was written with value 500
        self.assertAlmostEqual(float(vol.data.mean()) + 1024.0, 500.0, delta=1.0)

    def test_note_mentions_4d(self):
        info = dcm.read_case_header(self.folder)
        self.assertIn("4D", info.note)


class LongPathTest(unittest.TestCase):
    """KI-002 A: one over-long filename must not hide the whole series."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="fa_long_")
        self.folder = os.path.join(self.root, "series")
        os.makedirs(self.folder)
        for i in range(3):
            _slice(self.folder, f"IM{i:04d}.dcm", z=i * 2.0)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _make_long_name(self):
        """Rename one slice to a name that pushes the full path past 260 chars."""
        name = "0" * 235 + ".dcm"
        target = os.path.join(self.folder, name)
        if len(target) <= 260:
            self.skipTest("temp path too short to exceed MAX_PATH")
        source = os.path.join(self.folder, "IM0001.dcm")
        try:
            os.rename(dcm._host_path(source), dcm._host_path(target))
        except OSError as exc:                              # pragma: no cover
            self.skipTest(f"cannot create long path here: {exc}")
        return target

    @unittest.skipUnless(os.name == "nt", "Windows long-path behaviour")
    def test_series_is_still_detected(self):
        target = self._make_long_name()
        # sorted first: this is the file that used to poison the folder
        first = sorted(dcm._series_files(self.folder))[0]
        self.assertEqual(first, target)
        self.assertTrue(dcm._looks_like_dicom(first))

        cases = dcm.find_cases(self.root)
        self.assertEqual(len(cases), 1, "the series vanished because of one long name")

    @unittest.skipUnless(os.name == "nt", "Windows long-path behaviour")
    def test_volume_includes_the_long_named_slice(self):
        self._make_long_name()
        info = dcm.read_case_header(self.folder)
        vol = dcm.build_display_volume(info, max_dim=1400)
        self.assertEqual(vol.data.shape[0], 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
