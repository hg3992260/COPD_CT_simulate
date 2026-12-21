"""Volume geometry helpers shared by the VR and MPR renderers.

A volume is a regular grid stored in C order as ``data[z, y, x]`` (int16 HU).
``spacing`` is always given as ``(sx, sy, sz)`` in millimetres, matching the
X/Y/Z axis order that VTK expects for ``vtkImageData``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, Tuple

import numpy as np

AXES = ("axial", "coronal", "sagittal")


def fit_size(w: float, h: float, limit: int, floor: int = 64):
    """Clamp a render size to ``limit`` **without changing its aspect ratio**.

    The client draws every frame with ``object-fit: fill`` into the pane, so a
    one-axis clamp (what the renderers used to do) stretches the image: a
    maximised VR pane on a 2560 px window asked for 2560x1440, got 2400x1440
    and was drawn 6.7% wider; on a 3440 px window the error was 43%.
    """
    w = max(1, int(round(float(w))))
    h = max(1, int(round(float(h))))
    scale = min(1.0, float(limit) / float(max(w, h, 1)))
    if scale < 1.0:
        w = max(1, int(round(w * scale)))
        h = max(1, int(round(h * scale)))
    return max(floor, w), max(floor, h)


@dataclass
class VolumeStats:
    hu_min: float = -1000.0
    hu_max: float = 3000.0
    p01: float = -400.0
    p50: float = 0.0
    p95: float = 800.0
    p999: float = 2000.0
    body_bbox: Tuple[int, int, int, int, int, int] = (0, 0, 0, 0, 0, 0)

    def as_dict(self) -> Dict:
        return {
            "hu_min": self.hu_min,
            "hu_max": self.hu_max,
            "p01": self.p01,
            "p50": self.p50,
            "p95": self.p95,
            "p999": self.p999,
            "body_bbox": list(self.body_bbox),
        }


@dataclass
class Volume:
    """Display-grid volume: what both the VR and the MPR views sample."""

    data: np.ndarray                 # (nz, ny, nx) int16 HU
    spacing: Tuple[float, float, float]   # (sx, sy, sz) mm
    origin: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    stats: VolumeStats = field(default_factory=VolumeStats)

    # ------------------------------------------------------------------ basics
    @property
    def nz(self) -> int:
        return int(self.data.shape[0])

    @property
    def ny(self) -> int:
        return int(self.data.shape[1])

    @property
    def nx(self) -> int:
        return int(self.data.shape[2])

    @property
    def shape_zyx(self) -> Tuple[int, int, int]:
        return self.nz, self.ny, self.nx

    def counts(self) -> Dict[str, int]:
        return {"axial": self.nz, "coronal": self.ny, "sagittal": self.nx}

    def spacing_for(self, axis: str) -> float:
        sx, sy, sz = self.spacing
        return {"axial": sz, "coronal": sy, "sagittal": sx}[axis]

    def pixel_spacing_for(self, axis: str) -> Tuple[float, float]:
        """``(row_mm, col_mm)`` of a slice — the physical size of one pixel.

        The MPR renderer must scale rows and columns by *different* factors or a
        coronal/sagittal view is stretched by ``slice spacing / pixel spacing``
        (5–10x on typical MR).  Rows always run along z for coronal/sagittal
        because :meth:`slice2d` flips the stack into row order.
        """
        sx, sy, sz = self.spacing
        pair = {
            "axial": (sy, sx),        # rows = y, cols = x
            "coronal": (sz, sx),      # rows = z, cols = x
            "sagittal": (sz, sy),     # rows = z, cols = y
        }[axis]
        out = []
        for v in pair:
            try:
                v = float(v)
            except (TypeError, ValueError):
                v = 1.0
            if not math.isfinite(v) or v <= 0:
                v = 1.0
            out.append(v)
        return out[0], out[1]

    def size_mm(self) -> Tuple[float, float, float]:
        sx, sy, sz = self.spacing
        return self.nx * sx, self.ny * sy, self.nz * sz

    def diagonal_mm(self) -> float:
        x, y, z = self.size_mm()
        return math.sqrt(x * x + y * y + z * z)

    # ----------------------------------------------------------------- slicing
    def slice2d(self, axis: str, index: int) -> np.ndarray:
        """Return a 2D view of ``axis`` at ``index``.

        Rows/columns of the returned array are documented in ``AXIS_MAP`` so
        the MPR renderer and the UI agree on the mouse -> voxel mapping.
        """
        index = int(np.clip(index, 0, self.counts()[axis] - 1))
        if axis == "axial":                       # rows = y, cols = x
            return self.data[index, :, :]
        if axis == "coronal":                     # rows = -z, cols = x
            return self.data[:, index, :][::-1, :]
        if axis == "sagittal":                    # rows = -z, cols = y
            return self.data[:, :, index][::-1, :]
        raise ValueError(f"unknown axis {axis!r}")

    def axis_labels(self, axis: str):
        """(row semantic, col semantic, row_flipped) for the given axis."""
        return {
            "axial": (("y", "x"), False),
            "coronal": (("z", "x"), True),
            "sagittal": (("z", "y"), True),
        }[axis]

    def voxel_from_rowcol(self, axis: str, row: float, col: float) -> Dict[str, float]:
        """Convert a row/column position inside a slice into voxel indices."""
        row = float(np.clip(row, 0, self.nz - 1))
        col = float(np.clip(col, 0, self.ny - 1))
        if axis == "axial":
            return {"x": col, "y": row, "z": None}
        if axis == "coronal":
            return {"x": col, "y": None, "z": (self.nz - 1) - row}
        return {"x": None, "y": col, "z": (self.nz - 1) - row}

    def resample_vr(self, max_dim: int = 640) -> "Volume":
        """Down-sample with block averaging for the volume renderer."""
        k = max(1, int(math.ceil(max(self.nz, self.ny, self.nx) / float(max_dim))))
        if k == 1:
            return Volume(self.data, self.spacing, self.origin, self.stats)

        def reduce_axis(a: np.ndarray, axis: int, kk: int) -> np.ndarray:
            n = a.shape[axis] // kk
            if n == 0:
                return a.take([0], axis=axis)
            sl = [slice(None)] * a.ndim
            sl[axis] = slice(0, n * kk)
            a = a[tuple(sl)]
            shape = list(a.shape)
            shape[axis:axis + 1] = [n, kk]
            return a.reshape(shape).mean(axis=axis + 1)

        small = self.data.astype(np.float32)
        for axis, kk in ((2, k), (1, k), (0, k)):
            small = reduce_axis(small, axis, kk)
        sx, sy, sz = self.spacing
        return Volume(
            np.rint(small).astype(np.int16),
            (sx * k, sy * k, sz * k),
            self.origin,
            self.stats,
        )

    def voxels_of(self, world) -> Dict[str, float]:
        sx, sy, sz = self.spacing
        ox, oy, oz = self.origin
        return {
            "x": (world[0] - ox) / sx,
            "y": (world[1] - oy) / sy,
            "z": (world[2] - oz) / sz,
        }


def compute_stats(data: np.ndarray, sample_step: int = 3) -> VolumeStats:
    """Cheap HU statistics + body bounding box (used for presets and thumbnails)."""
    sub = data[::sample_step, ::sample_step, ::sample_step]
    flat = sub.astype(np.float32, copy=False).ravel()
    body = flat[flat > -400.0]
    if body.size < 1024:
        body = flat
    p = np.percentile(body, [1, 50, 95, 99.9])
    stats = VolumeStats(
        hu_min=float(flat.min()),
        hu_max=float(flat.max()),
        p01=float(p[0]),
        p50=float(p[1]),
        p95=float(p[2]),
        p999=float(p[3]),
    )
    mask = data > -400
    if mask.any():
        zz, yy, xx = np.nonzero(mask)
        stats.body_bbox = (int(zz.min()), int(yy.min()), int(xx.min()),
                           int(zz.max()), int(yy.max()), int(xx.max()))
    return stats
