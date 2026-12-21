"""VR editing tools: polygon cut and brush erase (screen space -> voxel masks).

The volume renderer shows a *down sampled* working grid.  Screen-space
operations are converted to voxel masks by projecting every working-grid voxel
through the camera matrix that was active when the user drew the shape.  This
is the same idea as the ssd_vr MCP ``vr_cut_apply`` operation (points in frame
pixel coordinates, ``inside`` / ``outside`` polygons, brush radius), but the
projection is done here in numpy so it also works with an off-screen render
window.

The VR *crop* is not a voxel edit: it is implemented as view-frustum clipping
planes in ``vr.py``, so it never touches the volume data.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw

CHUNK_VOXELS = 2_500_000


@dataclass
class VROp:
    """A single destructive edit, replayable using the camera it was made with.

    ``points`` + ``matrix`` describe screen-space edits (polygon cut / brush
    erase).  ``box`` / ``sphere`` describe world-space edits in mm, which is
    what an agent should use to talk about "切掉 z > 300 的部分" reproducibly.
    ``voxels`` / ``bbox_*`` are filled in after the op runs so the affected
    range can be read back.
    """

    kind: str                       # "cut" | "erase"
    mode: str = "inside"            # "inside" | "outside" (cut only)
    points: List[List[float]] = field(default_factory=list)
    ref_w: int = 0
    ref_h: int = 0
    matrix: List[List[float]] = field(default_factory=list)
    radius: float = 0.0             # erase brush radius (px); 0 for polygon cut
    label: str = ""
    box: Optional[List[float]] = None       # [x0,y0,z0,x1,y1,z1] mm
    sphere: Optional[List[float]] = None    # [cx,cy,cz,r] mm
    voxels: int = 0                          # voxels this op removed (working grid)
    bbox_voxel: Optional[List[int]] = None   # [x0,x1,y0,y1,z0,z1] 工作格体素
    bbox_mm: Optional[List[float]] = None    # 同一范围的世界坐标 mm

    @property
    def space(self) -> str:
        return "world" if (self.box is not None or self.sphere is not None) else "screen"

    def as_dict(self) -> Dict:
        return {
            "kind": self.kind,
            "mode": self.mode,
            "space": self.space,
            "points": self.points,
            "ref_w": self.ref_w,
            "ref_h": self.ref_h,
            "radius": self.radius,
            "label": self.label,
            "matrix": self.matrix,
            "box_mm": self.box,
            "sphere_mm": self.sphere,
            "voxels": self.voxels,
            "bbox_voxel": self.bbox_voxel,
            "bbox_mm": self.bbox_mm,
        }


@dataclass
class OpState:
    ops: List[VROp] = field(default_factory=list)

    def can_undo(self) -> bool:
        return bool(self.ops)

    def push(self, op: VROp) -> None:
        self.ops.append(op)
        if len(self.ops) > 40:
            self.ops.pop(0)

    def pop(self) -> Optional[VROp]:
        return self.ops.pop() if self.ops else None

    def clear(self) -> None:
        self.ops.clear()


def shape_mask(points: Sequence[Sequence[float]], w: int, h: int,
               radius: float = 0.0) -> np.ndarray:
    """Rasterise a polygon (or a brush stroke) into a boolean frame mask."""
    img = Image.new("L", (max(1, int(w)), max(1, int(h))), 0)
    d = ImageDraw.Draw(img)
    pts = [(float(p[0]), float(p[1])) for p in points if p is not None]
    if not pts:
        return np.zeros((h, w), dtype=bool)
    if radius > 0:
        r = float(radius)
        if len(pts) == 1:
            d.ellipse([pts[0][0] - r, pts[0][1] - r, pts[0][0] + r, pts[0][1] + r], fill=255)
        else:
            d.line(pts, fill=255, width=max(1, int(round(2 * r))), joint="curve")
            for p in (pts[0], pts[-1]):
                d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=255)
    else:
        if len(pts) >= 3:
            d.polygon(pts, fill=255)
        else:
            d.line(pts, fill=255, width=3)
    return np.asarray(img) > 0


def project_region(matrix: np.ndarray, shape_zyx: Tuple[int, int, int],
                   spacing: Tuple[float, float, float], w: int, h: int,
                   mask2d: np.ndarray, invert: bool = False,
                   cancel=None, progress=None) -> np.ndarray:
    """Return a ``(nz, ny, nx)`` boolean mask of voxels whose projection hits mask2d."""
    nz, ny, nx = shape_zyx
    sx, sy, sz = spacing
    xs = np.arange(nx, dtype=np.float32) * np.float32(sx)
    ys = np.arange(ny, dtype=np.float32) * np.float32(sy)
    zs = np.arange(nz, dtype=np.float32) * np.float32(sz)

    m = np.asarray(matrix, dtype=np.float32)
    ax = xs[:, None] * m[0:4, 0][None, :]      # (nx,4)
    ay = ys[:, None] * m[0:4, 1][None, :]      # (ny,4)
    out = np.zeros((nz, ny, nx), dtype=bool)

    chunk = max(1, min(nz, CHUNK_VOXELS // max(1, ny * nx)))
    for z0 in range(0, nz, chunk):
        z1 = min(nz, z0 + chunk)
        az = (zs[z0:z1, None] * m[0:4, 2][None, :]) + m[0:4, 3][None, :]
        cx = az[:, None, None, 0] + ay[None, :, None, 0] + ax[None, None, :, 0]
        cy = az[:, None, None, 1] + ay[None, :, None, 1] + ax[None, None, :, 1]
        cw = az[:, None, None, 3] + ay[None, :, None, 3] + ax[None, None, :, 3]
        np.maximum(cw, np.float32(1e-6), out=cw)
        ndx = cx / cw
        ndy = cy / cw
        px = (ndx * 0.5 + 0.5) * w
        py = (1.0 - (ndy * 0.5 + 0.5)) * h
        ok = (px >= 0) & (px < w) & (py >= 0) & (py < h) & (cw > 0)
        ix = np.clip(px.astype(np.int32), 0, w - 1)
        iy = np.clip(py.astype(np.int32), 0, h - 1)
        hit = np.zeros(cx.shape, dtype=bool)
        hit[ok] = mask2d[iy[ok], ix[ok]]
        out[z0:z1] = hit
        if progress:
            progress((z0 + (z1 - z0)) / float(nz))
        if cancel is not None and cancel():
            break
    if invert:
        np.logical_not(out, out=out)
    return out


def _box_mask(box: Sequence[float], shape_zyx: Tuple[int, int, int],
              spacing: Tuple[float, float, float], invert: bool = False) -> np.ndarray:
    """World-space box (mm) -> voxel mask on the working grid."""
    nz, ny, nx = shape_zyx
    sx, sy, sz = spacing
    out = np.zeros(shape_zyx, dtype=bool)
    x0, y0, z0, x1, y1, z1 = [float(v) for v in box]
    i0 = max(0, int(math.ceil(min(x0, x1) / max(1e-9, sx))))
    i1 = min(nx - 1, int(math.floor(max(x0, x1) / max(1e-9, sx))))
    j0 = max(0, int(math.ceil(min(y0, y1) / max(1e-9, sy))))
    j1 = min(ny - 1, int(math.floor(max(y0, y1) / max(1e-9, sy))))
    k0 = max(0, int(math.ceil(min(z0, z1) / max(1e-9, sz))))
    k1 = min(nz - 1, int(math.floor(max(z0, z1) / max(1e-9, sz))))
    if i0 <= i1 and j0 <= j1 and k0 <= k1:
        out[k0:k1 + 1, j0:j1 + 1, i0:i1 + 1] = True
    if invert:
        np.logical_not(out, out=out)
    return out


def _sphere_mask(sphere: Sequence[float], shape_zyx: Tuple[int, int, int],
                 spacing: Tuple[float, float, float]) -> np.ndarray:
    """World-space sphere (cx, cy, cz, r in mm) -> voxel mask."""
    nz, ny, nx = shape_zyx
    sx, sy, sz = spacing
    cx_, cy_, cz_, r = [float(v) for v in sphere]
    r = max(0.0, r)
    i0 = max(0, int(math.floor((cx_ - r) / max(1e-9, sx))))
    i1 = min(nx - 1, int(math.ceil((cx_ + r) / max(1e-9, sx))))
    j0 = max(0, int(math.floor((cy_ - r) / max(1e-9, sy))))
    j1 = min(ny - 1, int(math.ceil((cy_ + r) / max(1e-9, sy))))
    k0 = max(0, int(math.floor((cz_ - r) / max(1e-9, sz))))
    k1 = min(nz - 1, int(math.ceil((cz_ + r) / max(1e-9, sz))))
    out = np.zeros(shape_zyx, dtype=bool)
    if i0 > i1 or j0 > j1 or k0 > k1:
        return out
    xs = np.arange(i0, i1 + 1, dtype=np.float32) * np.float32(sx)
    ys = np.arange(j0, j1 + 1, dtype=np.float32) * np.float32(sy)
    zs = np.arange(k0, k1 + 1, dtype=np.float32) * np.float32(sz)
    dz = (zs - np.float32(cz_))[:, None, None]
    dy = (ys - np.float32(cy_))[None, :, None]
    dx = (xs - np.float32(cx_))[None, None, :]
    out[k0:k1 + 1, j0:j1 + 1, i0:i1 + 1] = (dx * dx + dy * dy + dz * dz) <= np.float32(r * r)
    return out


def region_mask(op: VROp, shape_zyx: Tuple[int, int, int],
                spacing: Tuple[float, float, float],
                progress=None, cancel=None) -> np.ndarray:
    """Voxel mask of one op (world-space box / sphere, else screen projection)."""
    invert = (op.kind == "cut" and op.mode == "outside")
    if op.box is not None:
        return _box_mask(op.box, shape_zyx, spacing, invert=invert)
    if op.sphere is not None:
        return _sphere_mask(op.sphere, shape_zyx, spacing)
    brush = op.radius if op.kind == "erase" else 0.0
    mask2d = shape_mask(op.points, op.ref_w, op.ref_h, brush)
    return project_region(np.asarray(op.matrix, dtype=float), shape_zyx, spacing,
                          op.ref_w, op.ref_h, mask2d, invert=invert,
                          cancel=cancel, progress=progress)


def mask_bbox(mask: Optional[np.ndarray],
              spacing: Tuple[float, float, float]) -> Tuple[Optional[List[int]], Optional[List[float]]]:
    """Axis-aligned bounding box of a mask: ([x0,x1,y0,y1,z0,z1], mm 版本)。"""
    if mask is None or not bool(mask.any()):
        return None, None
    z_any = mask.any(axis=(1, 2))
    y_any = mask.any(axis=(0, 2))
    x_any = mask.any(axis=(0, 1))
    z0 = int(np.argmax(z_any))
    z1 = int(len(z_any) - np.argmax(z_any[::-1]) - 1)
    y0 = int(np.argmax(y_any))
    y1 = int(len(y_any) - np.argmax(y_any[::-1]) - 1)
    x0 = int(np.argmax(x_any))
    x1 = int(len(x_any) - np.argmax(x_any[::-1]) - 1)
    sx, sy, sz = spacing
    voxel = [x0, x1, y0, y1, z0, z1]
    mm = [round(x0 * sx, 2), round(x1 * sx, 2), round(y0 * sy, 2),
          round(y1 * sy, 2), round(z0 * sz, 2), round(z1 * sz, 2)]
    return voxel, mm


def compose_mask(ops: Sequence[VROp], shape_zyx: Tuple[int, int, int],
                 spacing: Tuple[float, float, float],
                 progress=None, cancel=None) -> Optional[np.ndarray]:
    """Union of all edits on the VR working grid."""
    if not ops:
        return None
    total = np.zeros(shape_zyx, dtype=bool)
    n = len(ops)
    for i, op in enumerate(ops):
        part = region_mask(op, shape_zyx, spacing,
                           cancel=cancel,
                           progress=(lambda f, i=i: progress and progress((i + f) / n)))
        total |= part
        if cancel is not None and cancel():
            break
    return total
