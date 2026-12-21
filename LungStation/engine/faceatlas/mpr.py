"""Multiplanar reconstruction (MPR) slice rendering.

Everything is rendered server-side so the three panes always share the exact
same geometry (crosshair, window/level, crop rectangle, zoom) that the engine
also uses for the volume renderer.
"""

from __future__ import annotations

import io
import math
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw

from .volume import Volume, fit_size

WINDOW_PRESETS: List[Dict] = [
    {"name": "soft", "label": "软组织", "center": 250.0, "width": 2500.0},
    {"name": "skin", "label": "皮肤", "center": 120.0, "width": 700.0},
    {"name": "muscle", "label": "肌肉", "center": 90.0, "width": 480.0},
    {"name": "fat", "label": "脂肪", "center": -180.0, "width": 420.0},
    {"name": "bone", "label": "骨/牙", "center": 1100.0, "width": 2600.0},
    {"name": "wide", "label": "宽窗", "center": 600.0, "width": 4200.0},
]


def window_presets() -> List[Dict]:
    return WINDOW_PRESETS


def auto_window(vol: Volume) -> Tuple[float, float]:
    c = float(np.clip(vol.stats.p50, -400, 1500))
    hi = float(min(vol.stats.p999, c + 4000))
    w = max(200.0, hi - c + 0.35 * (c - vol.stats.p01))
    return round(c, 1), round(w, 1)


class MPRView:
    """Stateless renderer: the caller passes the whole view state per frame."""

    def render(self, vol: Volume, axis: str, w: int, h: int,
               wl: Dict[str, float], crosshair: Dict[str, int],
               show_crosshair: bool = True, zoom: float = 1.0,
               pan: Tuple[float, float] = (0.0, 0.0),
               quality: int = 90) -> Tuple[bytes, Dict]:
        w, h = fit_size(w, h, 3000)      # keep the aspect ratio
        index = int(crosshair["z"] if axis == "axial" else
                    crosshair["y"] if axis == "coronal" else crosshair["x"])
        counts = vol.counts()
        index = int(np.clip(index, 0, counts[axis] - 1))

        sl = vol.slice2d(axis, index)
        rows, cols = int(sl.shape[0]), int(sl.shape[1])

        center = float(wl.get("center", 250.0))
        width = max(1.0, float(wl.get("width", 2500.0)))
        lo = center - 0.5 * width
        scale_val = 255.0 / width
        # Scale in millimetres, not pixels.  A coronal/sagittal slice has rows
        # along z (3-6 mm apart) and columns along x/y (0.4-0.75 mm); square
        # pixels stretch it by slice_spacing / pixel_spacing — up to 10x.
        row_mm, col_mm = vol.pixel_spacing_for(axis)
        zoom = max(0.1, min(12.0, float(zoom)))
        ppm = min(w / (cols * col_mm), h / (rows * row_mm)) * zoom
        scale_x = max(0.02, ppm * col_mm)
        scale_y = max(0.02, ppm * row_mm)
        # uint8 conversion of the *visible* region only
        offx = (w - cols * scale_x) / 2.0 + float(pan[0])
        offy = (h - rows * scale_y) / 2.0 + float(pan[1])

        sx0 = max(0, int(math.floor(-offx / scale_x)))
        sx1 = min(cols, int(math.ceil((w - offx) / scale_x)))
        sy0 = max(0, int(math.floor(-offy / scale_y)))
        sy1 = min(rows, int(math.ceil((h - offy) / scale_y)))
        if sx1 <= sx0 or sy1 <= sy0:
            sx0, sx1, sy0, sy1 = 0, cols, 0, rows

        sub = sl[sy0:sy1, sx0:sx1].astype(np.float32)
        gray = np.clip((sub - lo) * scale_val, 0, 255).astype(np.uint8)
        tw = max(1, int(round((sx1 - sx0) * scale_x)))
        th = max(1, int(round((sy1 - sy0) * scale_y)))
        im = Image.fromarray(gray, mode="L")
        if (tw, th) != (sx1 - sx0, sy1 - sy0):
            im = im.resize((tw, th), Image.BILINEAR)
        canvas = Image.new("RGB", (w, h), (0, 0, 0))
        px = int(round(offx + sx0 * scale_x))
        py = int(round(offy + sy0 * scale_y))
        canvas.paste(im.convert("RGB"), (px, py))

        cross_px = [None, None]
        if show_crosshair:
            cross_px = self._draw_crosshair(canvas, vol, axis, index, crosshair,
                                            scale_x, scale_y, offx, offy)

        buf = io.BytesIO()
        canvas.save(buf, format="JPEG", quality=int(quality), subsampling=0)
        meta = {
            "axis": axis,
            "index": index,
            "count": counts[axis],
            "rows": rows,
            "cols": cols,
            "w": w,
            "h": h,
            "scale": ppm,
            "scale_x": scale_x,
            "scale_y": scale_y,
            "row_mm": row_mm,
            "col_mm": col_mm,
            "offx": offx,
            "offy": offy,
            "flip_row": vol.axis_labels(axis)[1],
            "spacing_mm": vol.spacing_for(axis),
            "pos_mm": round(float(index * vol.spacing_for(axis)), 3),
            "crosshair_px": cross_px,
            "wl": {"center": center, "width": width},
        }
        return buf.getvalue(), meta

    # ------------------------------------------------------------------ helpers
    def _draw_crosshair(self, canvas: Image.Image, vol: Volume, axis: str,
                        index: int, crosshair: Dict[str, int],
                        scale_x: float, scale_y: float,
                        offx: float, offy: float):
        nz, ny, nx = vol.shape_zyx
        if axis == "axial":
            col, row = crosshair["x"], crosshair["y"]
        elif axis == "coronal":
            col, row = crosshair["x"], (nz - 1) - crosshair["z"]
        else:
            col, row = crosshair["y"], (nz - 1) - crosshair["z"]
        u = offx + (col + 0.5) * scale_x
        v = offy + (row + 0.5) * scale_y
        w, h = canvas.size
        if not (-2 < u < w + 2 and -2 < v < h + 2):
            return [None, None]
        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)
        color = (255, 170, 40, 210)
        d.line([(u, 0), (u, h)], fill=color, width=1)
        d.line([(0, v), (w, v)], fill=color, width=1)
        r = 5
        d.ellipse([u - r, v - r, u + r, v + r], outline=color, width=1)
        canvas.paste(Image.alpha_composite(canvas.convert("RGBA"), overlay).convert("RGB"))
        return [round(u, 1), round(v, 1)]
