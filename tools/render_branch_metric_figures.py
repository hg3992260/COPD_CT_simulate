#!/usr/bin/env python3
"""Render coronal branch centerlines colored by per-branch WA%."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import nibabel as nib
import numpy as np
from matplotlib import colormaps
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage


def _font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    name = "segoeuib.ttf" if bold else "segoeui.ttf"
    try:
        return ImageFont.truetype(str(Path("C:/Windows/Fonts") / name), size)
    except OSError:
        return ImageFont.load_default()


def _fit_tile(image: Image.Image, label: str) -> Image.Image:
    width, height, header = 320, 285, 30
    canvas = Image.new("RGB", (width, height), (10, 15, 21))
    copy = image.copy()
    copy.thumbnail((width - 10, height - header - 10), Image.Resampling.LANCZOS)
    canvas.paste(copy, ((width - copy.width) // 2, header + (height - header - copy.height) // 2))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, width, header), fill=(18, 27, 35))
    draw.text((10, 7), label, fill=(225, 235, 243), font=_font(13, bold=True))
    return canvas


def _load_metrics(path: Path) -> dict[str, dict[str, dict[str, str]]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    grouped: dict[str, dict[str, dict[str, str]]] = {}
    for row in rows:
        grouped.setdefault(row["case_id"], {})[row["branch_id"]] = row
    return grouped


def _render_case(
    case_id: str,
    ct_path: Path,
    label_path: Path,
    branch_metrics: dict[str, dict[str, str]],
) -> Image.Image:
    ct_image = nib.load(str(ct_path))
    ct = np.asanyarray(ct_image.dataobj).astype(np.float32)
    labels = np.asanyarray(nib.load(str(label_path)).dataobj).astype(np.int16)
    if ct.shape != labels.shape:
        raise RuntimeError(f"Geometry mismatch for {case_id}: {ct.shape} vs {labels.shape}")

    ct_projection = np.min(ct, axis=1)
    ct_projection = np.clip(ct_projection, -1350.0, 150.0)
    gray = ((ct_projection + 1350.0) / 1500.0 * 255).astype(np.uint8)
    base = Image.fromarray(gray, mode="L").convert("RGB")

    labels_projection = np.zeros(labels.shape[0::2], dtype=np.int16)
    selected_wa = np.full(labels.shape[0::2], np.nan, dtype=float)
    for x in range(labels.shape[0]):
        for z in range(labels.shape[2]):
            values = labels[x, :, z]
            candidates = values[values > 0]
            if not len(candidates):
                continue
            best_id = None
            best_wa = -1.0
            for branch_number in np.unique(candidates):
                branch_id = f"B{int(branch_number):03d}"
                row = branch_metrics.get(branch_id)
                if not row:
                    continue
                wa = float(row["wa_pct_median"])
                if wa > best_wa:
                    best_id = int(branch_number)
                    best_wa = wa
            if best_id is not None:
                labels_projection[x, z] = best_id
                selected_wa[x, z] = best_wa

    valid = labels_projection > 0
    alpha = ndimage.gaussian_filter(valid.astype(float), sigma=0.7)
    colored = np.zeros((*labels_projection.shape, 3), dtype=np.uint8)
    normalized = np.clip((selected_wa - 20.0) / 60.0, 0.0, 1.0)
    rgba = (colormaps["turbo"](np.nan_to_num(normalized, nan=0.0))[:, :, :3] * 255).astype(np.uint8)
    colored[valid] = rgba[valid]
    overlay = Image.fromarray(colored, mode="RGB")
    alpha_image = Image.fromarray((alpha * 255).astype(np.uint8), mode="L")
    base.paste(overlay, (0, 0), alpha_image)

    rows, cols = np.where(labels_projection > 0)
    if len(rows):
        margin = 18
        left = max(0, int(cols.min()) - margin)
        right = min(base.width, int(cols.max()) + margin + 1)
        top = max(0, int(rows.min()) - margin)
        bottom = min(base.height, int(rows.max()) + margin + 1)
        base = base.crop((left, top, right, bottom))
    return _fit_tile(base, f"{case_id} | WA% COLOR MAP")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ct_nifti_dir", type=Path)
    parser.add_argument("branch_label_dir", type=Path)
    parser.add_argument("branch_csv", type=Path)
    parser.add_argument("output_jpg", type=Path)
    args = parser.parse_args()

    metrics = _load_metrics(args.branch_csv)
    cases = sorted(
        path.name.removesuffix(".nii.gz").removesuffix("_branch_labels")
        for path in args.branch_label_dir.glob("*_branch_labels.nii.gz")
    )
    panels = []
    for case_id in cases:
        panels.append(
            _render_case(
                case_id,
                args.ct_nifti_dir / f"{case_id}_ct.nii.gz",
                args.branch_label_dir / f"{case_id}_branch_labels.nii.gz",
                metrics[case_id],
            )
        )
    columns = 3
    rows = (len(panels) + columns - 1) // columns
    sheet = Image.new("RGB", (columns * 320, rows * 285), (8, 12, 17))
    for index, panel in enumerate(panels):
        sheet.paste(panel, ((index % columns) * 320, (index // columns) * 285))
    sheet.save(args.output_jpg, "JPEG", quality=74, optimize=True, progressive=True)
    print(f"Wrote {args.output_jpg} ({args.output_jpg.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
