#!/usr/bin/env python3
"""Quantify lung volume and LAA-950 from axial chest CT DICOM series.

The tool reads DICOM in place. It never writes into the source series.
Patient identifiers and folder names are intentionally omitted from its
tabular output; cases are labelled CASE_01, CASE_02, and so on.
"""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import nibabel as nib
import pydicom
import SimpleITK as sitk
from nibabel.processing import resample_from_to


LAA_THRESHOLD_HU = -950.0

LOBE_MASKS = {
    "left_upper": "lung_upper_lobe_left.nii.gz",
    "left_lower": "lung_lower_lobe_left.nii.gz",
    "right_upper": "lung_upper_lobe_right.nii.gz",
    "right_middle": "lung_middle_lobe_right.nii.gz",
    "right_lower": "lung_lower_lobe_right.nii.gz",
}

REGION_LABELS = {
    "all": "whole_lung",
    "right": "right_lung",
    "left": "left_lung",
    "left_upper": "left_upper_lobe",
    "left_lower": "left_lower_lobe",
    "right_upper": "right_upper_lobe",
    "right_middle": "right_middle_lobe",
    "right_lower": "right_lower_lobe",
}


@dataclass(frozen=True)
class SeriesCandidate:
    series_uid: str
    files: tuple[Path, ...]
    slice_thickness_mm: float
    rows: int
    columns: int


def _series_candidates(case_dir: Path) -> list[SeriesCandidate]:
    groups: dict[str, list[tuple[Path, pydicom.Dataset]]] = defaultdict(list)
    for path in case_dir.rglob("*"):
        if not path.is_file():
            continue
        try:
            ds = pydicom.dcmread(path, stop_before_pixels=True, force=True)
        except Exception:
            continue
        if str(getattr(ds, "Modality", "")).upper() != "CT":
            continue
        uid = str(getattr(ds, "SeriesInstanceUID", "")).strip()
        if uid:
            groups[uid].append((path, ds))

    candidates: list[SeriesCandidate] = []
    for uid, items in groups.items():
        first = items[0][1]
        image_type = {str(value).upper() for value in getattr(first, "ImageType", [])}
        if len(items) < 20 or "LOCALIZER" in image_type or "DERIVED" in image_type:
            continue
        rows = int(getattr(first, "Rows", 0) or 0)
        columns = int(getattr(first, "Columns", 0) or 0)
        thickness = float(getattr(first, "SliceThickness", 0) or 0)
        if rows < 256 or columns < 256 or thickness <= 0:
            continue
        candidates.append(
            SeriesCandidate(
                series_uid=uid,
                files=tuple(path for path, _ in items),
                slice_thickness_mm=thickness,
                rows=rows,
                columns=columns,
            )
        )
    return candidates


def _load_series(series: SeriesCandidate) -> sitk.Image:
    reader = sitk.ImageSeriesReader()
    parent = str(series.files[0].parent)
    names = reader.GetGDCMSeriesFileNames(parent, series.series_uid)
    if names:
        reader.SetFileNames(names)
    else:
        reader.SetFileNames([str(path) for path in series.files])
    return reader.Execute()


def _choose_thin_axial_series(case_dir: Path) -> SeriesCandidate:
    candidates = _series_candidates(case_dir)
    if not candidates:
        raise RuntimeError("No original axial CT series with at least 20 slices")
    return min(
        candidates,
        key=lambda item: (
            item.slice_thickness_mm,
            -len(item.files),
            item.series_uid,
        ),
    )


def _read_aligned_mask(path: Path, reference: sitk.Image) -> np.ndarray:
    mask = nib.load(str(path))
    direction = np.asarray(reference.GetDirection(), dtype=float).reshape(3, 3)
    spacing = np.asarray(reference.GetSpacing(), dtype=float)
    lps_affine = np.eye(4)
    lps_affine[:3, :3] = direction @ np.diag(spacing)
    lps_affine[:3, 3] = reference.GetOrigin()
    ras_affine = np.diag([-1.0, -1.0, 1.0, 1.0]) @ lps_affine

    if mask.shape != reference.GetSize() or not np.allclose(mask.affine, ras_affine):
        mask = resample_from_to(mask, (reference.GetSize(), ras_affine), order=0)
    data = np.asanyarray(mask.dataobj)
    return np.transpose(data, (2, 1, 0)) > 0


def _load_lobes(mask_dir: Path, image: sitk.Image) -> dict[str, np.ndarray]:
    lobes = {}
    missing = []
    for name, filename in LOBE_MASKS.items():
        path = mask_dir / filename
        if not path.is_file():
            missing.append(filename)
            continue
        lobes[name] = _read_aligned_mask(path, image)
    if missing:
        raise RuntimeError(f"Missing lobe masks in {mask_dir}: {', '.join(missing)}")
    return lobes


def _resolve_lobe_dir(mask_root: Path, case_number: int) -> Path:
    if (mask_root / LOBE_MASKS["left_upper"]).is_file():
        return mask_root
    return mask_root / f"CASE_{case_number:02d}_lobes"


def _metrics(
    hu: np.ndarray,
    region: np.ndarray,
    voxel_volume_ml: float,
) -> dict[str, float]:
    lung_voxels = int(np.count_nonzero(region))
    laa_voxels = int(np.count_nonzero(region & (hu < LAA_THRESHOLD_HU)))
    lung_ml = lung_voxels * voxel_volume_ml
    laa_ml = laa_voxels * voxel_volume_ml
    return {
        "lung_ml": lung_ml,
        "laa950_ml": laa_ml,
        "laa950_pct": 100.0 * laa_voxels / lung_voxels if lung_voxels else float("nan"),
    }


def _case_metrics(
    case_dir: Path,
    *,
    slice_start: int | None,
    slice_end: int | None,
    lobe_mask_dir: Path,
) -> dict[str, str | int | float]:
    series = _choose_thin_axial_series(case_dir)
    image = _load_series(series)
    hu = sitk.GetArrayFromImage(image).astype(np.float32, copy=False)
    lobes = _load_lobes(lobe_mask_dir, image)
    right = np.logical_or.reduce(
        [lobes["right_upper"], lobes["right_middle"], lobes["right_lower"]]
    )
    left = np.logical_or.reduce([lobes["left_upper"], lobes["left_lower"]])

    slice_count = hu.shape[0]
    start = 1 if slice_start is None else slice_start
    end = slice_count if slice_end is None else slice_end
    if start < 1 or end > slice_count or start > end:
        raise ValueError(f"Slice range must satisfy 1 <= start <= end <= {slice_count}")

    selection = np.zeros(slice_count, dtype=bool)
    selection[start - 1:end] = True
    selection = selection[:, None, None]
    right = right & selection
    left = left & selection
    all_lungs = right | left

    spacing = tuple(float(value) for value in image.GetSpacing())
    voxel_volume_ml = float(np.prod(spacing)) / 1000.0
    regions = {
        "all": _metrics(hu, all_lungs, voxel_volume_ml),
        "right": _metrics(hu, right, voxel_volume_ml),
        "left": _metrics(hu, left, voxel_volume_ml),
    }
    for name, mask in lobes.items():
        regions[name] = _metrics(hu, mask & selection, voxel_volume_ml)
    row: dict[str, str | int | float] = {
        "mask_method": "lobes",
        "slice_count": slice_count,
        "slice_start": start,
        "slice_end": end,
        "slice_thickness_mm": series.slice_thickness_mm,
        "spacing_x_mm": spacing[0],
        "spacing_y_mm": spacing[1],
        "spacing_z_mm": spacing[2],
    }
    direction = np.asarray(image.GetDirection(), dtype=float).reshape(3, 3)
    origin = np.asarray(image.GetOrigin(), dtype=float)
    start_point = origin + direction @ np.array([0.0, 0.0, (start - 1) * spacing[2]])
    end_point = origin + direction @ np.array([0.0, 0.0, (end - 1) * spacing[2]])
    row["slice_start_z_mm"] = float(start_point[2])
    row["slice_end_z_mm"] = float(end_point[2])
    for name, values in regions.items():
        for metric, value in values.items():
            row[f"{name}_{metric}"] = value
    return row


def _write_csv(rows: list[dict[str, str | int | float]], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _write_long_csv(rows: list[dict[str, str | int | float]], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    columns = (
        "case_id",
        "region",
        "slice_start",
        "slice_end",
        "slice_start_z_mm",
        "slice_end_z_mm",
        "lung_ml",
        "laa950_ml",
        "laa950_pct",
    )
    with output.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            for region, label in REGION_LABELS.items():
                writer.writerow(
                    {
                        "case_id": row["case_id"],
                        "region": label,
                        "slice_start": row["slice_start"],
                        "slice_end": row["slice_end"],
                        "slice_start_z_mm": row["slice_start_z_mm"],
                        "slice_end_z_mm": row["slice_end_z_mm"],
                        "lung_ml": row[f"{region}_lung_ml"],
                        "laa950_ml": row[f"{region}_laa950_ml"],
                        "laa950_pct": row[f"{region}_laa950_pct"],
                    }
                )


def _print_summary(rows: list[dict[str, str | int | float]]) -> None:
    headers = (
        "Case",
        "Slices",
        "Lung mL",
        "Right mL",
        "Left mL",
        "LAA mL",
        "LAA%",
        "Right LAA%",
        "Left LAA%",
    )
    print("\t".join(headers))
    for row in rows:
        values = (
            row["case_id"],
            f'{row["slice_start"]}-{row["slice_end"]}',
            f'{float(row["all_lung_ml"]):.1f}',
            f'{float(row["right_lung_ml"]):.1f}',
            f'{float(row["left_lung_ml"]):.1f}',
            f'{float(row["all_laa950_ml"]):.1f}',
            f'{float(row["all_laa950_pct"]):.2f}',
            f'{float(row["right_laa950_pct"]):.2f}',
            f'{float(row["left_laa950_pct"]):.2f}',
        )
        print("\t".join(values))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Directory containing one folder per case")
    parser.add_argument("--case", type=int, action="append", help="1-based case number; repeatable")
    parser.add_argument("--slice-start", type=int, help="1-based first selected slice")
    parser.add_argument("--slice-end", type=int, help="1-based last selected slice")
    parser.add_argument(
        "--lobe-mask-dir",
        type=Path,
        help="Directory containing TotalSegmentator lobe NIfTI masks",
    )
    parser.add_argument(
        "--export-series-dir",
        type=Path,
        help="Write each selected series as CASE_xx_ct.nii.gz for downstream segmentation",
    )
    parser.add_argument(
        "--export-only",
        action="store_true",
        help="Only export selected series; do not calculate metrics",
    )
    parser.add_argument("--output-csv", type=Path, help="Optional path for a UTF-8 CSV result")
    parser.add_argument(
        "--output-long-csv",
        type=Path,
        help="Optional one-row-per-region CSV path",
    )
    args = parser.parse_args()
    if not args.export_only and args.lobe_mask_dir is None:
        parser.error("--lobe-mask-dir is required unless --export-only is used")

    case_dirs = sorted(path for path in args.root.iterdir() if path.is_dir())
    if not case_dirs:
        parser.error(f"No case folders found under {args.root}")

    selected: list[tuple[int, Path]]
    if args.case:
        selected = [(index, case_dirs[index - 1]) for index in args.case]
    else:
        selected = list(enumerate(case_dirs, start=1))

    rows = []
    for case_number, case_dir in selected:
        mask_dir = (
            _resolve_lobe_dir(args.lobe_mask_dir, case_number)
            if args.lobe_mask_dir is not None
            else None
        )
        if args.export_series_dir:
            image = _load_series(_choose_thin_axial_series(case_dir))
            args.export_series_dir.mkdir(parents=True, exist_ok=True)
            sitk.WriteImage(
                image,
                str(args.export_series_dir / f"CASE_{case_number:02d}_ct.nii.gz"),
            )
        if args.export_only:
            continue
        row = _case_metrics(
            case_dir,
            slice_start=args.slice_start,
            slice_end=args.slice_end,
            lobe_mask_dir=mask_dir,
        )
        row["case_id"] = f"CASE_{case_number:02d}"
        rows.append(row)

    if not rows:
        print(f"Exported {len(selected)} selected series to {args.export_series_dir}")
        return 0

    _print_summary(rows)
    if args.output_csv:
        _write_csv(rows, args.output_csv)
        print(f"\nCSV: {args.output_csv}")
    if args.output_long_csv:
        _write_long_csv(rows, args.output_long_csv)
        print(f"CSV (long): {args.output_long_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
