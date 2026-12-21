#!/usr/bin/env python3
"""Render de-identified CT segmentation previews for the JNDX HTML report."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import nibabel as nib
import numpy as np
import SimpleITK as sitk
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

from tools.quantify_ct import _choose_thin_axial_series, _load_series


WINDOW_LOW = -1350.0
WINDOW_HIGH = 150.0
LOBES = (
    ("RUL", "lung_upper_lobe_right.nii.gz", (232, 151, 43)),
    ("RML", "lung_middle_lobe_right.nii.gz", (216, 194, 55)),
    ("RLL", "lung_lower_lobe_right.nii.gz", (145, 98, 184)),
    ("LUL", "lung_upper_lobe_left.nii.gz", (55, 126, 202)),
    ("LLL", "lung_lower_lobe_left.nii.gz", (48, 166, 143)),
)


def _font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    name = "segoeuib.ttf" if bold else "segoeui.ttf"
    try:
        return ImageFont.truetype(str(Path("C:/Windows/Fonts") / name), size)
    except OSError:
        return ImageFont.load_default()


def _load_mask(path: Path, expected_shape: tuple[int, int, int]) -> np.ndarray:
    image = nib.load(str(path))
    data = np.asanyarray(image.dataobj) > 0
    if data.shape != expected_shape:
        data = np.transpose(data, (2, 1, 0))
    if data.shape != expected_shape:
        raise RuntimeError(f"Mask geometry mismatch: {path}")
    return data


def _window(ct_slice: np.ndarray) -> Image.Image:
    clipped = np.clip(ct_slice, WINDOW_LOW, WINDOW_HIGH)
    gray = ((clipped - WINDOW_LOW) / (WINDOW_HIGH - WINDOW_LOW) * 255).astype(np.uint8)
    return Image.fromarray(gray, mode="L").convert("RGB")


def _overlay_slice(
    ct_slice: np.ndarray,
    masks: list[tuple[np.ndarray, tuple[int, int, int]]],
) -> Image.Image:
    image = _window(ct_slice)
    rgba = np.zeros((*ct_slice.shape, 4), dtype=np.uint8)
    for mask, color in masks:
        edge = mask & ~ndimage.binary_erosion(mask, iterations=1)
        rgba[mask] = (*color, 78)
        rgba[edge] = (*color, 245)
    layer = Image.fromarray(rgba, mode="RGBA")
    return Image.alpha_composite(image.convert("RGBA"), layer).convert("RGB")


def _crop_to_mask(image: Image.Image, mask: np.ndarray, margin: int = 24) -> Image.Image:
    rows, columns = np.where(mask)
    if len(rows) == 0:
        return image
    top = max(0, int(rows.min()) - margin)
    bottom = min(image.height, int(rows.max()) + margin + 1)
    left = max(0, int(columns.min()) - margin)
    right = min(image.width, int(columns.max()) + margin + 1)
    return image.crop((left, top, right, bottom))


def _fit_tile(image: Image.Image, size: tuple[int, int], label: str) -> Image.Image:
    width, height = size
    header = 32
    canvas = Image.new("RGB", (width, height), (13, 18, 24))
    copy = image.copy()
    copy.thumbnail((width - 10, height - header - 10), Image.Resampling.LANCZOS)
    x = (width - copy.width) // 2
    y = header + (height - header - copy.height) // 2
    canvas.paste(copy, (x, y))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, width, header), fill=(19, 27, 35))
    draw.text((12, 8), label, fill=(224, 234, 242), font=_font(14, bold=True))
    return canvas


def _compose_grid(
    panels: list[Image.Image],
    columns: int,
    output: Path,
    quality: int = 78,
) -> None:
    width = max(panel.width for panel in panels)
    height = max(panel.height for panel in panels)
    rows = int(np.ceil(len(panels) / columns))
    sheet = Image.new("RGB", (columns * width, rows * height), (9, 14, 20))
    for index, panel in enumerate(panels):
        x = (index % columns) * width
        y = (index // columns) * height
        sheet.paste(panel, (x, y))
    sheet.save(output, "JPEG", quality=quality, optimize=True, progressive=True)


def _save_web_copy(
    source: Path,
    target: Path,
    max_size: tuple[int, int],
    quality: int = 62,
) -> None:
    image = Image.open(source).convert("RGB")
    image.thumbnail(max_size, Image.Resampling.LANCZOS)
    image.save(target, "JPEG", quality=quality, optimize=True, progressive=True)


def _load_lobes(mask_dir: Path, shape: tuple[int, int, int]) -> dict[str, np.ndarray]:
    return {
        name: _load_mask(mask_dir / filename, shape)
        for name, filename, _ in LOBES
    }


def _plane_slice(
    array: np.ndarray,
    plane: str,
    index: int,
) -> np.ndarray:
    if plane == "axial":
        return np.fliplr(array[index, :, :])
    if plane == "coronal":
        return np.flipud(array[:, index, :])
    if plane == "sagittal":
        return np.flipud(array[:, :, index])
    raise ValueError(f"Unknown plane: {plane}")


def _best_slice(mask: np.ndarray, plane: str) -> int:
    if plane == "axial":
        scores = mask.sum(axis=(1, 2))
    elif plane == "coronal":
        scores = mask.sum(axis=(0, 2))
    elif plane == "sagittal":
        scores = mask.sum(axis=(0, 1))
    else:
        raise ValueError(plane)
    return int(np.argmax(scores))


def _lobe_panel(
    ct: np.ndarray,
    lobes: dict[str, np.ndarray],
    plane: str,
    title: str,
) -> Image.Image:
    union = np.logical_or.reduce(list(lobes.values()))
    index = _best_slice(union, plane)
    ct_slice = _plane_slice(ct, plane, index)
    mask_slices = [
        (_plane_slice(lobes[name], plane, index), color)
        for name, _, color in LOBES
    ]
    image = _overlay_slice(ct_slice, mask_slices)
    mask_slice = _plane_slice(union, plane, index)
    image = _crop_to_mask(image, mask_slice)
    return _fit_tile(image, (330, 330), title)


def _single_lobe_panel(
    ct: np.ndarray,
    lobe: np.ndarray,
    color: tuple[int, int, int],
    title: str,
) -> Image.Image:
    index = _best_slice(lobe, "axial")
    ct_slice = _plane_slice(ct, "axial", index)
    mask_slice = _plane_slice(lobe, "axial", index)
    image = _overlay_slice(ct_slice, [(mask_slice, color)])
    image = _crop_to_mask(image, mask_slice)
    return _fit_tile(image, (260, 260), title)


def _airway_projection(
    ct: np.ndarray,
    lumen: np.ndarray,
    wall: np.ndarray,
    axis: int,
    title: str,
) -> Image.Image:
    ct_projection = np.min(ct, axis=axis)
    lumen_projection = np.max(lumen, axis=axis)
    wall_projection = np.max(wall, axis=axis)
    image = _overlay_slice(
        ct_projection,
        [
            (wall_projection, (244, 142, 40)),
            (lumen_projection, (40, 208, 235)),
        ],
    )
    union = lumen_projection | wall_projection
    image = _crop_to_mask(image, union, margin=20)
    return _fit_tile(image, (440, 410), title)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data_root", type=Path)
    parser.add_argument("lobe_mask_root", type=Path)
    parser.add_argument("airway_mask_root", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    web_dir = args.output_dir / "web"
    web_dir.mkdir(parents=True, exist_ok=True)

    case_dirs = sorted(path for path in args.data_root.iterdir() if path.is_dir())
    cases: list[dict] = []
    for number, case_dir in enumerate(case_dirs, start=1):
        image = _load_series(_choose_thin_axial_series(case_dir))
        ct = sitk.GetArrayFromImage(image)
        mask_dir = args.lobe_mask_root / f"CASE_{number:02d}_lobes"
        cases.append(
            {
                "id": f"CASE_{number:02d}",
                "ct": ct,
                "lobes": _load_lobes(mask_dir, ct.shape),
            }
        )

    overview = [
        _lobe_panel(case["ct"], case["lobes"], "axial", f'{case["id"]} | AXIAL LOBES')
        for case in cases
    ]
    _compose_grid(overview, 3, args.output_dir / "lobe_axial_overview.jpg")

    for lobe_name, _, lobe_color in LOBES:
        panels = [
            _single_lobe_panel(
                case["ct"],
                case["lobes"][lobe_name],
                lobe_color,
                f'{case["id"]} | {lobe_name}',
            )
            for case in cases
        ]
        lobe_output = args.output_dir / f"lobe_{lobe_name}.jpg"
        _compose_grid(
            panels,
            3,
            lobe_output,
            quality=70,
        )
        _save_web_copy(
            lobe_output,
            web_dir / f"lobe_{lobe_name}.jpg",
            max_size=(540, 360),
            quality=55,
        )

    detail_case = cases[3]
    detail = [
        _lobe_panel(
            detail_case["ct"],
            detail_case["lobes"],
            plane,
            f"CASE_04 | {plane.upper()} LOBES",
        )
        for plane in ("axial", "coronal", "sagittal")
    ]
    _compose_grid(detail, 3, args.output_dir / "case04_lobes_three_planes.jpg")

    all_airway_panels = []
    for case in cases:
        case_id = case["id"]
        airway_dir = args.airway_mask_root / case_id
        lumen = _load_mask(airway_dir / "lung_airways.nii.gz", case["ct"].shape)
        wall = _load_mask(airway_dir / "lung_airways_wall.nii.gz", case["ct"].shape)
        airway_panels = [
            _airway_projection(case["ct"], lumen, wall, 1, f"{case_id} | CORONAL AIRWAY MIP")
        ]
        airway_panels.append(
            _airway_projection(case["ct"], lumen, wall, 2, f"{case_id} | SAGITTAL AIRWAY MIP")
        )
        airway_output = args.output_dir / f"airway_{case_id}.jpg"
        _compose_grid(airway_panels, 2, airway_output, quality=72)
        _save_web_copy(
            airway_output,
            web_dir / f"airway_{case_id}.jpg",
            max_size=(620, 300),
            quality=56,
        )
        all_airway_panels.extend(airway_panels)
    _compose_grid(
        all_airway_panels,
        4,
        args.output_dir / "airway_all_cases.jpg",
        quality=72,
    )

    for path in sorted(args.output_dir.glob("*.jpg")):
        print(f"{path.name}\t{path.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
