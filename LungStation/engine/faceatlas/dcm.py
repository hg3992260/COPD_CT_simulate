"""DICOM discovery, header scanning and display-grid cache building.

microCT face specimens arrive as one DICOM series per sample (a few hundred to
a few thousand 16-bit CT slices).  Loading a full series takes minutes and
gigabytes, so we (1) read headers only for the sample list, and (2) build a
down sampled *display grid* volume once per sample and cache it as a .npy
memmap-friendly file.
"""

from __future__ import annotations

import glob
import hashlib
import itertools
import json
import math
import os
import re
import time
from dataclasses import dataclass, asdict
from typing import Callable, Dict, Iterable, List, Optional, Tuple

import numpy as np

from .volume import Volume, compute_stats

DICOM_EXTS = (".dcm", ".dicom", ".ima")
# Names that live in DICOM media folders but never carry a slice.  ``VERSION``
# and ``LOCKFILE`` are extension-less, so the "no dot = slice" rule used to
# count them as images and inflate the slice count by one.
NON_IMAGE_NAMES = {"dicomdir", "version", "lockfile"}
# Extensions that are certainly not a DICOM slice.  Everything else is *tried*
# and the bytes decide: PACS exports name slices after their SOP instance UID
# (``2.25.100000…``), microCT converters use bare numbers (``0001``), and some
# tools write no extension at all.  A whitelist of ``.dcm``/``.dicom``/``.ima``
# silently hides all of those.
_NON_DICOM_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".svg",
    ".pdf", ".txt", ".log", ".ini", ".cfg", ".xml", ".json", ".yml", ".yaml",
    ".html", ".htm", ".csv", ".tsv", ".md", ".doc", ".docx", ".xls", ".xlsx",
    ".ppt", ".pptx", ".mp4", ".avi", ".mov", ".mkv", ".mp3", ".wav",
    ".zip", ".rar", ".7z", ".gz", ".tar", ".bz2", ".xz",
    ".nii", ".nrrd", ".mha", ".mhd", ".raw", ".vag", ".vgl",
    ".stl", ".obj", ".ply", ".vtk", ".vti", ".mhd", ".dcmdir",
    ".py", ".js", ".css", ".sh", ".bat", ".ps1", ".exe", ".dll",
}
# PACS also uses a UID as a *folder* name; such names carry no meaning.
_UID_LIKE = re.compile(r"^\d+(?:\.\d+)+$")
MAX_SHORT_PATH = 240        # above this, Windows needs the \\?\ prefix
CACHE_VERSION = 6           # 6 = oblique stacks are resampled to world axes


def _env_scan_depth(default: int = 8) -> int:
    """Directory depth the scanner descends to (``FA_SCAN_DEPTH`` overrides).

    Real PACS exports nest as ``patient/study/series-id/hash/series``; the old
    hard-coded 4 silently returned "0 samples" for such trees.
    """
    try:
        return max(1, int(os.environ.get("FA_SCAN_DEPTH", "") or default))
    except (TypeError, ValueError):
        return default


SCAN_DEPTH = _env_scan_depth()


@dataclass
class CaseInfo:
    id: str
    name: str
    path: str                 # folder that holds the series
    files: int
    patient: str = ""
    series: str = ""
    uid: str = ""                             # SeriesInstanceUID when known
    study: str = ""
    modality: str = ""
    dims: Tuple[int, int, int] = (0, 0, 0)     # nz, ny, nx (original)
    spacing: Tuple[float, float, float] = (1.0, 1.0, 1.0)
    bytes_total: int = 0
    cached: bool = False
    display_dims: Tuple[int, int, int] = (0, 0, 0)
    error: str = ""
    kind: str = "dicom"                     # "dicom" | "vg"
    source: str = ""                        # .vag / .vgl file for VG projects
    needs_convert: bool = False
    note: str = ""

    @property
    def size_mb(self) -> float:
        return self.bytes_total / (1024.0 * 1024.0)

    def as_dict(self) -> Dict:
        d = asdict(self)
        d["size_mb"] = round(self.size_mb, 1)
        d["dims"] = list(self.dims)
        d["display_dims"] = list(self.display_dims)
        d["spacing"] = list(self.spacing)
        return d


def _is_junk_name(name: str) -> bool:
    """True when the name cannot be a slice.  Unknown names are *not* junk."""
    low = name.lower()
    if not low or low.startswith("."):
        return True
    if low in NON_IMAGE_NAMES:            # DICOMDIR / VERSION / LOCKFILE
        return True
    ext = os.path.splitext(low)[1]
    if ext:
        return ext in _NON_DICOM_EXTS
    # Extension-less: real slices carry a number (IM0001, 0001); side-cars such
    # as the PACS ``info`` SeriesModel do not.
    return not any(ch.isdigit() for ch in low)


def _is_dicom_name(name: str) -> bool:
    """Could this name be a slice?  Only a cheap pre-filter — bytes decide later."""
    return not _is_junk_name(name)


def _series_files(folder: str) -> List[str]:
    entries = [e for e in os.scandir(folder) if e.is_file()]
    cand = sorted(e.path for e in entries if _is_dicom_name(e.name))
    if cand:
        return cand
    # Every name looked like junk, yet the bytes may still be DICOM (a slice
    # saved as ``slice.png``).  Reset the filter and let the content decide.
    rest = sorted(e.path for e in entries if not e.name.startswith("."))
    if rest and _any_looks_like_dicom(rest):
        return rest
    return []


def _looks_like_folder_hash(name: str) -> bool:
    """Opaque PACS folder names: ``DEMOA001`` / ``DEMOB002`` / a series UID."""
    if not name:
        return False
    if re.fullmatch(r"[A-Z0-9]{6,12}", name):
        return True
    return bool(_UID_LIKE.match(name))


def _host_path(path: str) -> str:
    """Extended-length form (``\\\\?\\``) so 260+ character DICOM names still open.

    ``os.scandir`` happily lists such files, but every later ``open``/``stat``
    fails with ``FileNotFoundError`` unless the prefix is present.
    """
    if os.name != "nt" or not path or path.startswith("\\\\?\\"):
        return path
    try:
        absolute = os.path.abspath(path)
    except (OSError, ValueError):
        return path
    if len(absolute) < MAX_SHORT_PATH:
        return absolute
    if absolute.startswith("\\\\"):
        return "\\\\?\\UNC\\" + absolute[2:]
    return "\\\\?\\" + absolute


def _looks_like_dicom(path: str) -> bool:
    """``DICM`` at offset 128, or a preamble-less dataset pydicom can parse."""
    try:
        with open(_host_path(path), "rb") as fh:
            head = fh.read(132)
    except (OSError, ValueError):
        return False
    if len(head) == 132 and head[128:132] == b"DICM":
        return True
    return _parses_as_image(path)


def _parses_as_image(path: str) -> bool:
    """Some exports write a bare dataset with no Part-10 preamble.

    They have no ``DICM`` marker but pydicom reads them with ``force=True``, so
    a magic-only test reports "not DICOM" for a perfectly valid series.
    """
    try:
        import pydicom

        ds = pydicom.dcmread(_host_path(path), stop_before_pixels=True, force=True)
    except Exception:                                       # noqa: BLE001
        return False
    return _is_image_dataset(ds)


def _probe_candidates(files: List[str], limit: int = 8) -> List[str]:
    """A cheap spread of files to test for the DICOM magic.

    Never assume ``files[0]`` is readable: one over-long name used to hide a
    whole series (see docs/known-issues.md, KI-002).
    """
    if len(files) <= limit * 3:
        return list(files)
    step = max(1, len(files) // limit)
    picks = list(files[:limit]) + list(files[-limit:]) + list(files[::step][:limit])
    seen = set()
    unique = []
    for path in picks:
        if path not in seen:
            seen.add(path)
            unique.append(path)
    return unique


def _any_looks_like_dicom(files: List[str], limit: int = 8) -> bool:
    return any(_looks_like_dicom(path) for path in _probe_candidates(files, limit))


def _is_image_dataset(ds) -> bool:
    """True for an object that actually carries a slice image.

    ``DICOMDIR``, structured reports and other media-storage objects share the
    folder with the slices and pass the extension test, but they have no
    ``Rows``/``Columns`` and no ``ImagePositionPatient``.
    """
    try:
        rows = int(getattr(ds, "Rows", 0) or 0)
        cols = int(getattr(ds, "Columns", 0) or 0)
    except (TypeError, ValueError):
        return False
    if rows <= 0 or cols <= 0:
        return False
    # Only monochrome objects are slices.  A colour object (SamplesPerPixel 3,
    # e.g. the dose report / screenshot DICOMs that PACS exports write next to
    # the series) yields a (rows, cols, 3) pixel array and cannot be a slice.
    try:
        samples = int(getattr(ds, "SamplesPerPixel", 1) or 1)
    except (TypeError, ValueError):
        samples = 1
    return samples == 1


def _robust_spacing(zs, ds=None) -> float:
    """Slice spacing from the median consecutive gap, not from the first→last span.

    A single outlier position inflates the naive ``(z_last - z_first) / (n - 1)``
    by an arbitrary factor; the median gap ignores it.
    """
    diffs = sorted(b - a for a, b in zip(zs, zs[1:]) if (b - a) > 1e-6)
    if diffs:
        med = diffs[len(diffs) // 2]
        good = [d for d in diffs if abs(d - med) <= 0.2 * med]
        return sum(good) / len(good) if good else med
    for attr in ("SpacingBetweenSlices", "SliceThickness"):
        val = float(getattr(ds, attr, 0.0) or 0.0) if ds is not None else 0.0
        if val > 0 and math.isfinite(val):
            return val
    return 1.0


def _frame_count(ds) -> int:
    """Frames per object; enhanced MR/CT packs a whole volume into one file."""
    try:
        return max(1, int(getattr(ds, "NumberOfFrames", 1) or 1))
    except (TypeError, ValueError):
        return 1


def _shared_measures(ds) -> Tuple[Optional[Tuple[float, float]], float]:
    """``(sy, sx)`` and slice thickness from ``SharedFunctionalGroupsSequence``.

    Enhanced objects keep geometry there instead of the top level, so the plain
    tags read as empty and the spacing silently degrades to 1 mm.
    """
    seq = getattr(ds, "SharedFunctionalGroupsSequence", None)
    if not seq:
        return None, 0.0
    try:
        measures = seq[0].PixelMeasuresSequence[0]
    except (AttributeError, IndexError, KeyError, TypeError):
        return None, 0.0
    spacing = getattr(measures, "PixelSpacing", None)
    sx = sy = None
    if spacing is not None and len(spacing) >= 2:
        sy, sx = float(spacing[0]), float(spacing[1])
    thick = (getattr(measures, "SliceThickness", None)
             or getattr(measures, "SpacingBetweenSlices", None))
    return (None if sy is None else (sy, sx)), float(thick or 0.0)


def _slice_normal(ds):
    """Unit normal of the image plane, from ``ImageOrientationPatient``.

    Enhanced objects keep the orientation inside the functional groups, so the
    shared group is checked as a fallback.
    """
    iop = getattr(ds, "ImageOrientationPatient", None)
    if iop is None or len(iop) < 6:
        seq = getattr(ds, "SharedFunctionalGroupsSequence", None)
        try:
            iop = seq[0].PlaneOrientationSequence[0].ImageOrientationPatient
        except (AttributeError, IndexError, KeyError, TypeError):
            iop = None
    if iop is None or len(iop) < 6:
        return None
    try:
        row = np.array([float(v) for v in iop[:3]], dtype=np.float64)
        col = np.array([float(v) for v in iop[3:6]], dtype=np.float64)
    except (TypeError, ValueError):
        return None
    n = np.cross(row, col)
    norm = float(np.linalg.norm(n))
    if not math.isfinite(norm) or norm < 1e-6:
        return None
    return n / norm


def _slice_coord(ds, normal=None) -> Optional[float]:
    """Position along the stack direction, in mm.

    Projecting ``ImagePositionPatient`` on the plane normal is the only correct
    measure: a sagittal acquisition advances along X, so reading ``ipp[2]``
    alone makes every slice share one coordinate — spacing then reads 0 mm and
    the sort silently scrambles the stack.
    """
    ipp = getattr(ds, "ImagePositionPatient", None)
    if ipp is not None and len(ipp) >= 3:
        try:
            p = np.array([float(v) for v in ipp[:3]], dtype=np.float64)
        except (TypeError, ValueError):
            p = None
        if p is not None and bool(np.all(np.isfinite(p))):
            return float(p @ normal) if normal is not None else float(p[2])
    loc = getattr(ds, "SliceLocation", None)
    try:
        if loc is not None:
            return float(loc)
    except (TypeError, ValueError):
        pass
    return None


def _frame_z_positions(ds) -> List[float]:
    """Per-frame stack positions (empty for plain one-slice-per-file series)."""
    seq = getattr(ds, "PerFrameFunctionalGroupsSequence", None)
    if not seq:
        return []
    normal = _slice_normal(ds)
    out: List[float] = []
    for item in seq:
        pos = None
        plane = getattr(item, "PlanePositionSequence", None)
        if plane:
            pos = getattr(plane[0], "ImagePositionPatient", None)
        if pos is None:
            pos = getattr(item, "ImagePositionPatient", None)
        if pos is None or len(pos) < 3:
            return []                     # one gap is enough: synthesise instead
        try:
            p = np.array([float(v) for v in pos[:3]], dtype=np.float64)
        except (TypeError, ValueError):
            return []
        out.append(float(p @ normal) if normal is not None else float(p[2]))
    return out


def _diffusion_b_value(ds) -> Optional[float]:
    seq = getattr(ds, "PerFrameFunctionalGroupsSequence", None)
    if not seq:
        return None
    mr = getattr(seq[0], "MRDiffusionSequence", None)
    if not mr:
        return None
    try:
        return float(getattr(mr[0], "DiffusionBValue", None))
    except (TypeError, ValueError):
        return None


def _choose_volume(volumes: List[Tuple[str, object]]) -> Tuple[str, object]:
    """Pick one volume out of a 4D series (multi-frame files stacked in a folder).

    The b0 volume is the one worth showing — it has the anatomy, the rest are
    diffusion-weighted.  Fall back to the lowest instance number.
    """
    if len(volumes) == 1:
        return volumes[0]

    def key(item: Tuple[str, object]):
        path, ds = item
        b = _diffusion_b_value(ds)
        is_b0 = b is not None and abs(b) < 1e-6
        return (0 if is_b0 else 1, b if b is not None else 1e30,
                int(getattr(ds, "InstanceNumber", 0) or 0), path)

    return min(volumes, key=key)


def _read_image_headers(files: List[str],
                        report: Optional[Callable[[float, str], None]] = None,
                        uid: str = "") -> List[Tuple[str, object]]:
    """Read every header, keep monochrome image objects only.

    ``uid`` keeps one series out of a folder that holds several (``""`` = no
    filtering).
    """
    import pydicom

    images: List[Tuple[str, object]] = []
    total = max(1, len(files))
    for i, path in enumerate(files):
        try:
            ds = pydicom.dcmread(_host_path(path), stop_before_pixels=True, force=True)
        except Exception:                                   # noqa: BLE001
            continue
        if not _is_image_dataset(ds):
            continue
        if uid and str(getattr(ds, "SeriesInstanceUID", "") or "") != uid:
            continue
        images.append((path, ds))
        if report and i and i % 200 == 0:
            report(0.01 + 0.09 * i / total, f"读取序列头 {i}/{total}")
    return images


def _slice_entries(images: List[Tuple[str, object]]):
    """Expand headers into ``(z, path, frame_index)`` slices, sorted by position.

    Returns ``(ds0, entries, multiframe)``.  ``frame_index`` is ``None`` for a
    plain one-image-per-file series; multi-frame objects contribute one entry
    per frame, all pointing at the same file so it is read only once.
    """
    volumes = [(path, ds) for path, ds in images if _frame_count(ds) > 1]
    if volumes:
        path, ds = _choose_volume(volumes)
        positions = _frame_z_positions(ds)
        if len(positions) != _frame_count(ds):
            # no per-frame positions: synthesise them from the thickness
            thick = _shared_measures(ds)[1] or float(getattr(ds, "SliceThickness", 0.0) or 0.0) or 1.0
            positions = [i * thick for i in range(_frame_count(ds))]
        entries = [(z, path, i) for i, z in enumerate(positions)]
        entries.sort(key=lambda t: (t[0], t[2]))
        return ds, entries, True

    entries = []
    normal = None
    for _path, ds in images:
        normal = _slice_normal(ds)
        if normal is not None:
            break
    for path, ds in images:
        z = _slice_coord(ds, normal)
        if z is None:
            thick = _shared_measures(ds)[1] or float(getattr(ds, "SliceThickness", 0.0) or 0.0) or 1.0
            z = float(len(entries)) * thick    # no position: keep read order
        entries.append((z, path, None))
    entries.sort(key=lambda t: t[0])
    ds0 = next(ds for path, ds in images if path == entries[0][1])
    return ds0, entries, False


def _rescale(ds) -> Tuple[float, float]:
    """Rescale slope/intercept, including Enhanced objects' functional groups."""
    slope = getattr(ds, "RescaleSlope", None)
    inter = getattr(ds, "RescaleIntercept", None)
    if slope is None or inter is None:
        seq = getattr(ds, "SharedFunctionalGroupsSequence", None)
        if seq:
            pvt = getattr(seq[0], "PixelValueTransformationSequence", None)
            if pvt:
                if slope is None:
                    slope = getattr(pvt[0], "RescaleSlope", None)
                if inter is None:
                    inter = getattr(pvt[0], "RescaleIntercept", None)
    return (float(slope) if slope is not None else 1.0,
            float(inter) if inter is not None else 0.0)


def _slice_to_hu(raw, slope: float, intercept: float, k: int,
                 ny_d: int, nx_d: int) -> np.ndarray:
    """One 2D frame -> display-grid int16 slice."""
    hu = raw.astype(np.float32) * slope + intercept
    if hu.ndim == 3:
        # Defensive: a colour object that slipped past _is_image_dataset().
        hu = hu.mean(axis=2)
    if k > 1:
        hu = _subsample_block(hu, k, 0)
        hu = _subsample_block(hu, k, 1)
    hu = hu[:ny_d, :nx_d]
    return np.clip(np.rint(hu), -32000, 32000).astype(np.int16)


VG_EXTS = (".vag", ".vgl")


def _vg_case(folder: str, name: str, members: List[str]) -> CaseInfo:
    path = os.path.join(folder, name)
    ident = "vg" + hashlib.sha1(path.lower().encode("utf-8")).hexdigest()[:10]
    total = 0
    for member in members:
        try:
            total += os.path.getsize(os.path.join(folder, member))
        except OSError:
            pass
    label = "VG 工程 (.vag 归档)" if name.lower().endswith(".vag") else "VG 工程 (.vgl + .raw)"
    return CaseInfo(
        id=ident,
        name=os.path.splitext(name)[0],
        path=path,
        files=len(members),
        bytes_total=total,
        kind="vg",
        source=path,
        needs_convert=True,
        note=label,
    )


def find_vg_projects(root: str, max_depth: int = SCAN_DEPTH) -> List[CaseInfo]:
    """Detect VG projects (``.vag`` archives or ``.vgl`` + ``.raw``) needing conversion.

    The conversion itself is done by the bundled face-atlas skill
    (``skill/face_atlas/scripts/vg_import.py``) — see ``vgconvert.py``.
    """
    root = os.path.abspath(root)
    if not os.path.isdir(root):
        return []
    out: List[CaseInfo] = []
    root_depth = root.rstrip("\\/").count(os.sep)
    for dirpath, dirnames, filenames in os.walk(root):
        depth = dirpath.rstrip("\\/").count(os.sep) - root_depth
        if depth > max_depth:
            dirnames[:] = []
            continue
        lower = [f.lower() for f in filenames]
        if any(f.endswith(".dcm") for f in lower):
            continue                                   # already a DICOM series
        vags = [f for f in filenames if f.lower().endswith(".vag")]
        vgls = [f for f in filenames if f.lower().endswith(".vgl")]
        raws = [f for f in filenames if f.lower().endswith(".raw")]
        for name in vags:
            if _already_converted(dirpath, name):
                continue
            out.append(_vg_case(dirpath, name, [name]))
        for name in vgls:
            if _already_converted(dirpath, name):
                continue
            stem = os.path.splitext(name)[0].lower()
            mate = next((r for r in raws if os.path.splitext(r)[0].lower() == stem), None)
            if mate is None:
                mate = raws[0] if raws else None
            if mate is None:
                continue
            out.append(_vg_case(dirpath, name, [name, mate]))
    return out


def _already_converted(folder: str, name: str) -> bool:
    """A ``<folder>/_converted/<stem>`` DICOM series means it is already done."""
    stem = os.path.splitext(name)[0]
    base = os.path.join(folder, "_converted", stem)
    if not os.path.isdir(base):
        return False
    for dirpath, _dirnames, filenames in os.walk(base):
        if any(f.lower().endswith(".dcm") for f in filenames):
            return True
    return False

def _series_uid_of(path: str) -> str:
    try:
        import pydicom

        ds = pydicom.dcmread(_host_path(path), stop_before_pixels=True, force=True)
    except Exception:                                       # noqa: BLE001
        return ""
    return str(getattr(ds, "SeriesInstanceUID", "") or "")


def _split_by_series(files: List[str]) -> List[Tuple[str, List[str]]]:
    """Split one folder into its series (a folder may hold several).

    Cheap on the common case: a spread of headers is enough to decide whether
    the folder holds more than one SeriesInstanceUID, and only then is every
    header read.
    """
    probe_uids = {_series_uid_of(p) for p in _probe_candidates(files, 12)}
    probe_uids.discard("")
    if len(probe_uids) <= 1:
        return [("", files)]
    groups: Dict[str, List[str]] = {}
    for path in files:
        groups.setdefault(_series_uid_of(path), []).append(path)
    # files whose UID could not be read ride along with the unnamed group
    return [(uid, paths) for uid, paths in sorted(groups.items())]


def find_cases(root: str, max_depth: int = SCAN_DEPTH) -> List[CaseInfo]:
    """Walk ``root`` and return one CaseInfo per DICOM series folder.

    ``max_depth`` defaults to :data:`SCAN_DEPTH` (8, ``FA_SCAN_DEPTH``
    overrides).  Four was too shallow for PACS media exports, which nest a
    series as ``patient/study/series-id/hash/series`` — the scanner reported
    "0 samples" for a tree that actually held a hundred series.
    """
    root = os.path.abspath(root)
    if not os.path.isdir(root):
        return []
    cases: List[CaseInfo] = []
    seen = set()
    root_depth = root.rstrip("\\/").count(os.sep)
    for dirpath, dirnames, filenames in os.walk(root):
        depth = dirpath.rstrip("\\/").count(os.sep) - root_depth
        if depth > max_depth:
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        files = _series_files(dirpath)
        if not files:
            continue
        if not _any_looks_like_dicom(files):
            continue
        for uid, group in _split_by_series(files):
            info = read_case_header(dirpath, group, uid=uid)
            if info is None:
                continue
            key = (info.path, info.uid)
            if key in seen:
                continue
            seen.add(key)
            cases.append(info)
            # Keep descending: media exports put a DICOMDIR (no images) in the
            # parent and the real series one level below, and a folder may hold
            # a few loose slices next to sibling series.
    cases.sort(key=lambda c: (os.path.dirname(c.path).lower(), c.name.lower()))
    return cases


def read_case_header(folder: str, files: Optional[List[str]] = None,
                     uid: str = "") -> Optional[CaseInfo]:
    """Cheap header read: the first and last *image* object only."""
    import pydicom

    files = files or _series_files(folder)
    if not files:
        return None

    def _first_image(paths):
        for path in paths:
            try:
                ds = pydicom.dcmread(_host_path(path), stop_before_pixels=True, force=True)
            except Exception:                               # noqa: BLE001
                continue
            if _is_image_dataset(ds):
                return path, ds
        return None, None

    def _first_any_image(paths):
        """First object that carries pixels at all (colour included)."""
        for path in paths:
            try:
                ds = pydicom.dcmread(_host_path(path), stop_before_pixels=True, force=True)
            except Exception:                               # noqa: BLE001
                continue
            try:
                if int(getattr(ds, "Rows", 0) or 0) > 0 and int(getattr(ds, "Columns", 0) or 0) > 0:
                    return path, ds
            except (TypeError, ValueError):
                continue
        return None, None

    head_path, first = _first_image(files)
    flat_image = False
    if head_path is None:
        # No volume slice, but the folder may still hold a DICOM image we can
        # show as a flat 2D object (colour dose report / secondary capture).
        head_path, first = _first_any_image(files)
        flat_image = head_path is not None
    if head_path is None or not hasattr(first, "Rows"):
        return None
    _, last = _first_image(reversed(files))
    last = last if last is not None else first

    frames = _frame_count(first)
    rows, cols = int(first.Rows), int(first.Columns)

    shared_px, shared_thick = _shared_measures(first)
    if shared_px is not None:
        sy, sx = shared_px
    else:
        ps = getattr(first, "PixelSpacing", None) or [1.0, 1.0]
        sx = float(ps[1]) if len(ps) > 1 else float(ps[0])
        sy = float(ps[0])

    sz = float(getattr(first, "SpacingBetweenSlices", 0.0)
               or shared_thick
               or getattr(first, "SliceThickness", 0.0)
               or 1.0)
    note = ""
    if flat_image:
        nz = 1
        sx = sy = sz = 1.0
        note = "二维图像（非体数据，无层间距）"
    elif frames > 1:
        positions = _frame_z_positions(first)
        if positions:
            sz = _robust_spacing(sorted(positions), first)
        nz = frames
        volumes = 1
        if len(files) > 1:
            volumes = len(files)
            note = f"多帧 4D：{volumes} 个容积 × {frames} 帧，加载 b0 / 首个容积"
        else:
            note = f"多帧：{frames} 帧"
    else:
        normal = _slice_normal(first)
        z0 = _slice_coord(first, normal)
        z1 = _slice_coord(last, normal)
        if z0 is not None and z1 is not None:
            dz = abs(z1 - z0) / max(1, len(files) - 1)
            if dz > 0:
                sz = dz
        # File names rarely sort in stack order, so the first/last pair can
        # span only a fraction of the series and the estimate collapses
        # (0.24 mm for a 7 mm stack).  Trust the declared thickness when the
        # estimate is wildly off; the real volume recomputes it from every
        # slice position in build_display_volume().
        declared = float(getattr(first, "SpacingBetweenSlices", 0.0)
                         or getattr(first, "SliceThickness", 0.0) or 0.0)
        if declared > 0 and (sz <= 0 or sz < 0.5 * declared or sz > 3.0 * declared):
            sz = declared
        nz = len(files)
    case_dir = os.path.dirname(folder.rstrip("\\/")) if os.path.basename(folder.rstrip("\\/")).lower() in (
        "dicom", "dcm", "series", "images") else folder
    base_name = os.path.basename(case_dir)
    series_desc = str(getattr(first, "SeriesDescription", "") or "").strip()
    name = series_desc if (series_desc and _looks_like_folder_hash(base_name)) else base_name
    if flat_image and series_desc:
        name = series_desc
    ident_src = os.path.abspath(folder) + (f"#{uid}" if uid else "")
    ident = hashlib.sha1(ident_src.encode("utf-8")).hexdigest()[:12]
    total = 0
    for f in files:
        try:
            total += os.path.getsize(_host_path(f))
        except OSError:
            pass
    info = CaseInfo(
        id=ident,
        name=name,
        path=os.path.abspath(folder),
        files=len(files),
        patient=str(getattr(first, "PatientName", "") or ""),
        series=str(getattr(first, "SeriesDescription", "") or ""),
        study=str(getattr(first, "StudyDescription", "") or ""),
        modality=str(getattr(first, "Modality", "") or ""),
        dims=(nz, rows, cols),
        spacing=(sx, sy, sz),
        bytes_total=total,
        note=note,
        kind="image" if flat_image else "dicom",
        uid=uid,
    )
    return info


# --------------------------------------------------------------------------- cache
def cache_dir(base: str, ident: str) -> str:
    path = os.path.join(base, ident)
    os.makedirs(path, exist_ok=True)
    return path


def cache_paths(base: str, ident: str) -> Tuple[str, str, str]:
    d = cache_dir(base, ident)
    return (os.path.join(d, "volume.npy"), os.path.join(d, "meta.json"), os.path.join(d, "thumb.jpg"))


def read_cache_meta(base: str, ident: str) -> Optional[Dict]:
    _, meta_path, _ = cache_paths(base, ident)
    if not os.path.isfile(meta_path):
        return None
    try:
        with open(meta_path, "r", encoding="utf-8") as fh:
            meta = json.load(fh)
    except Exception:
        return None
    if meta.get("cache_version") != CACHE_VERSION:
        return None
    vol_path = meta.get("volume_path")
    if not vol_path or not os.path.isfile(vol_path):
        return None
    return meta


def load_cached(base: str, ident: str) -> Optional[Volume]:
    meta = read_cache_meta(base, ident)
    if not meta:
        return None
    try:
        data = np.load(meta["volume_path"])
    except Exception:
        return None
    from .volume import VolumeStats
    stats = VolumeStats(**{k: meta["stats"][k] for k in VolumeStats.__dataclass_fields__})
    return Volume(data, tuple(meta["spacing"]), tuple(meta.get("origin", (0, 0, 0))), stats)


ProgressFn = Callable[[float, str], None]


def _subsample_block(a: np.ndarray, k: int, axis: int) -> np.ndarray:
    """Block-average ``a`` along ``axis`` by factor ``k``."""
    if k <= 1:
        return a
    n = a.shape[axis] // k
    if n == 0:
        return np.take(a, [0], axis=axis)
    sl = [slice(None)] * a.ndim
    sl[axis] = slice(0, n * k)
    a = a[tuple(sl)]
    shape = list(a.shape)
    shape[axis:axis + 1] = [n, k]
    return a.reshape(shape).mean(axis=axis + 1)


def _reformat_oblique(stack: np.ndarray, spacing: Tuple[float, float, float],
                      ipp0, row_cos, col_cos, normal,
                      budget_voxels: int = 120_000_000):
    """Resample a sagittal/coronal stack onto a world-axis-aligned grid.

    Stacking slices along z without the orientation matrix permutes the
    anatomical axes: a sagittal acquisition ends up with the patient's
    superior-inferior axis on the volume's x axis, so VR shows the anatomy
    lying on its side and MPR labels the wrong planes.  Sampling the slab in
    world coordinates fixes both.

    ``stack`` is ``(slice, row, col)``; returns ``(volume, (sx, sy, sz))`` with
    the same ``(z, y, x)`` array convention the rest of the app uses.
    """
    from scipy import ndimage

    n_sl, n_row, n_col = stack.shape
    sx, sy, sz = (float(v) for v in spacing)
    R = np.asarray(row_cos, dtype=float)          # direction of increasing col
    C = np.asarray(col_cos, dtype=float)          # direction of increasing row
    N = np.asarray(normal, dtype=float)
    p0 = np.asarray(ipp0, dtype=float)

    # (col, row, slice) -> world offset from the first voxel centre
    basis = np.column_stack([sx * R, sy * C, sz * N])
    try:
        inv = np.linalg.inv(basis)
    except np.linalg.LinAlgError:
        raise ValueError("degenerate orientation matrix")

    corners = np.array([
        p0 + sl * sz * N + rw * sy * C + cl * sx * R
        for sl in (0, n_sl - 1) for rw in (0, n_row - 1) for cl in (0, n_col - 1)
    ])
    lo = corners.min(axis=0)
    hi = corners.max(axis=0)
    extent = np.maximum(hi - lo, 1e-6)

    # isotropic grid at the finest in-plane resolution, coarsened until the
    # voxel budget is met (a 0.56 mm grid over a 360 mm slab is 165 M voxels)
    osp = max(1e-3, min(sx, sy))
    while True:
        dims = tuple(int(math.floor(e / osp)) + 1 for e in extent)   # (x, y, z)
        if float(np.prod(dims)) <= budget_voxels or osp >= 20.0:
            break
        osp *= 1.25
    nx_o, ny_o, nz_o = dims                                          # array is (z, y, x)

    # output array is (z, y, x) = world (Z, Y, X); scipy wants
    # input_index = M @ output_index + offset, both in array order
    M = inv[:, [2, 1, 0]] * osp
    off = inv @ (lo - p0)
    M = M[[2, 1, 0], :]                            # -> (slice, row, col)
    off = off[[2, 1, 0]]

    data = ndimage.affine_transform(stack.astype(np.float32), M, offset=off,
                                    output_shape=(nz_o, ny_o, nx_o),
                                    order=1, mode="constant", cval=-1024.0)
    return np.rint(data).astype(np.int16), (osp, osp, osp)


def _flat_volume(info: CaseInfo, max_dim: int,
                 report: Optional[ProgressFn] = None) -> Volume:
    """A single non-volume image (colour dose report) as a 1-slice volume.

    The viewer only knows volumes, so a secondary-capture screenshot is exposed
    as one slice; the colour channels are averaged to grey.
    """
    import pydicom

    files = _series_files(info.path)
    array = None
    slope = 1.0
    inter = 0.0
    for path in files:
        try:
            ds = pydicom.dcmread(_host_path(path), force=True)
        except Exception:                                   # noqa: BLE001
            continue
        if not hasattr(ds, "Rows"):
            continue
        if info.uid and str(getattr(ds, "SeriesInstanceUID", "") or "") != info.uid:
            continue
        array = ds.pixel_array
        slope, inter = _rescale(ds)
        break
    if array is None:
        raise RuntimeError(f"no readable image in {info.path}")
    if report:
        report(0.5, "二维图像：转换灰度…")
    if array.ndim == 3:
        array = array[..., :3].astype(np.float32).mean(axis=2) if array.shape[-1] >= 3 else array[..., 0]
    hu = array.astype(np.float32) * slope + inter
    rows, cols = hu.shape[:2]
    k = max(1, int(math.ceil(max(rows, cols) / float(max_dim))))
    if k > 1:
        hu = _subsample_block(_subsample_block(hu, k, 0), k, 1)
    data = np.clip(np.rint(hu), -32000, 32000).astype(np.int16)[None, ...]
    return Volume(data, (1.0, 1.0, 1.0), (0.0, 0.0, 0.0), compute_stats(data))


def build_display_volume(info: CaseInfo, max_dim: int = 1400,
                         progress: Optional[ProgressFn] = None) -> Volume:
    """Read the whole series and produce the display-grid HU volume."""
    import pydicom

    files = _series_files(info.path)
    if not files:
        raise RuntimeError(f"no DICOM slices in {info.path}")

    def report(pct: float, text: str) -> None:
        if progress:
            progress(max(0.0, min(1.0, pct)), text)

    report(0.01, "读取序列头…")
    images = _read_image_headers(files, report, uid=info.uid)
    if not images and info.kind == "image":
        return _flat_volume(info, max_dim, report)
    if not images:
        raise RuntimeError(f"no image slices in {info.path}")
    ds0, entries, multiframe = _slice_entries(images)
    rows, cols = int(ds0.Rows), int(ds0.Columns)
    nz = len(entries)
    if multiframe and not info.note:
        report(0.02, f"多帧序列：加载 {nz} 帧")

    shared_px, shared_thick = _shared_measures(ds0)
    if shared_px is not None:
        sy, sx = shared_px
    else:
        ps = getattr(ds0, "PixelSpacing", [1.0, 1.0])
        sy, sx = float(ps[0]), float(ps[1])
    sz = _robust_spacing([e[0] for e in entries], ds0)
    if not sz or not math.isfinite(sz) or sz <= 0:
        sz = float(shared_thick or getattr(ds0, "SliceThickness", 1.0) or 1.0)

    k = max(1, int(math.ceil(max(nz, rows, cols) / float(max_dim))))
    nz_d = len(range(0, nz, k))
    ny_d = rows // k
    nx_d = cols // k
    out = np.empty((nz_d, ny_d, nx_d), dtype=np.int16)

    report(0.10, f"读取像素 {nz} 层（降采样 1/{k}）…")
    t0 = time.time()
    cached_path = None
    cached_arr = None
    cached_slope = 1.0
    cached_inter = 0.0
    for di, si in enumerate(range(0, nz, k)):
        _z, path, frame = entries[si]
        if path != cached_path:
            ds = pydicom.dcmread(_host_path(path))
            cached_arr = ds.pixel_array
            cached_slope, cached_inter = _rescale(ds)
            cached_path = path
        raw = cached_arr[frame] if frame is not None else cached_arr
        out[di] = _slice_to_hu(raw, cached_slope, cached_inter, k, ny_d, nx_d)
        if di % 8 == 0:
            elapsed = time.time() - t0
            frac = (di + 1) / float(nz_d)
            eta = elapsed / frac - elapsed if frac > 0 else 0
            report(0.10 + 0.85 * frac,
                   f"读取像素 {di + 1}/{nz_d} 层 · 剩余约 {int(eta)}s")

    report(0.97, "统计 HU 直方图…")
    spacing = (sx * k, sy * k, sz * k)
    # A non-axial acquisition must be reformatted, otherwise its voxel axes are
    # the acquisition axes and both MPR and VR show the anatomy rotated.
    normal = _slice_normal(ds0)
    ipp0 = getattr(ds0, "ImagePositionPatient", None)
    if (normal is not None and ipp0 is not None and len(ipp0) >= 3
            and abs(float(normal[2])) < 0.95 and nz_d > 1 and ny_d > 1 and nx_d > 1):
        try:
            report(0.975, "非轴位采集：重采样到世界轴对齐网格…")
            iop = [float(v) for v in getattr(ds0, "ImageOrientationPatient")]
            out, spacing = _reformat_oblique(out, spacing, ipp0[:3], iop[:3], iop[3:6], normal)
            report(0.985, f"重采样完成：{out.shape[2]}×{out.shape[1]}×{out.shape[0]}")
        except Exception as exc:                            # noqa: BLE001
            # never lose a series because the reformat failed
            print(f"[faceatlas] oblique reformat skipped: {exc}")
    stats = compute_stats(out, sample_step=1 if out.size < 4e8 else 3)
    vol = Volume(out, spacing, (0.0, 0.0, 0.0), stats)
    report(1.0, "完成")
    return vol


def write_cache(base: str, info: CaseInfo, vol: Volume, max_dim: int) -> Dict:
    vol_path, meta_path, _ = cache_paths(base, info.id)
    np.save(vol_path, vol.data, allow_pickle=False)
    meta = {
        "cache_version": CACHE_VERSION,
        "volume_path": vol_path,
        "ident": info.id,
        "name": info.name,
        "source": info.path,
        "files": info.files,
        "dims": list(info.dims),
        "spacing": list(vol.spacing),
        "origin": list(vol.origin),
        "stats": vol.stats.as_dict(),
        "max_dim": max_dim,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    with open(meta_path, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    return meta


def make_thumbnail(info: CaseInfo, out_path: str, max_side: int = 320) -> bool:
    """Thumbnail straight from one DICOM slice (no full load needed)."""
    import pydicom
    from PIL import Image

    files = _series_files(info.path)
    if not files:
        return False
    try:
        middle = len(files) // 2
        candidate = None
        for step in (0, 1, -1, 2, -2, 3, -3, 5, -5):
            index = middle + step
            if not (0 <= index < len(files)):
                continue
            head = pydicom.dcmread(_host_path(files[index]), stop_before_pixels=True, force=True)
            if info.uid and str(getattr(head, "SeriesInstanceUID", "") or "") != info.uid:
                continue
            if _is_image_dataset(head) or info.kind == "image":
                candidate = files[index]
                break
        if candidate is None:
            return False
        ds = pydicom.dcmread(_host_path(candidate))
        raw = ds.pixel_array
        if _frame_count(ds) > 1:
            raw = raw[_frame_count(ds) // 2]
        if raw.ndim == 3:                       # colour screen capture
            raw = raw[..., :3].astype(np.float32).mean(axis=2)
        slope, inter = _rescale(ds)
        hu = raw.astype(np.float32) * slope + inter
        nonzero = hu[hu > 0]
        if nonzero.size:
            lo, hi = np.percentile(nonzero, [5, 99])
        else:
            lo, hi = 0.0, 1.0
        span = max(1.0, float(hi - lo))
        img = np.clip((hu - lo) / span * 255.0, 0, 255).astype(np.uint8)
        im = Image.fromarray(img, mode="L")
        im.thumbnail((max_side, max_side), Image.BILINEAR)
        im.save(out_path, quality=85)
        return True
    except Exception:
        return False
