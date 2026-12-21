"""Bridge to the bundled ``face-atlas`` skill (Stage 1a: surface-shell removal).

The skill (``skill/face_atlas/SKILL.md``) describes the *only* preprocessing step
that changes how the specimen looks in 3D:

    Stage 1a · 表面壳识别与剔除
    标本表面会稳定出现一层"伪组织"（介质与组织之间的部分容积层 + CT 重建边界
    过冲）。处理方式：标本掩膜**向内腐蚀 0.5 mm**。

This module implements exactly that step on the viewer's working grid:

1. build the specimen mask with an Otsu threshold (the skill's "介质谷底/标本" split),
2. erode the mask inwards by ``depth_mm`` (the skill's 0.5 mm),
3. the voxels that erosion removed form the *shell*; the renderer makes them
   transparent, which peels the outer shell away and exposes the interior.

Nothing here modifies the source data: the shell is only a render mask.
"""

from __future__ import annotations

import math
import os
import sys
from pathlib import Path
from typing import Callable, Dict, Optional, Tuple

import numpy as np
from scipy import ndimage as ndi

ProgressFn = Optional[Callable[[float, str], None]]

# The skill is bundled with the app (extraResources/skill/face_atlas).
def _resolve_skill_dir() -> Path:
    env = os.environ.get("FA_SKILL_DIR")
    if env and Path(env).is_dir():
        return Path(env)
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        meipass = Path(getattr(sys, "_MEIPASS", exe_dir))
        for candidate in (
            exe_dir.parent / "skill" / "face_atlas",
            exe_dir / "skill" / "face_atlas",
            meipass / "skill" / "face_atlas",
            meipass.parent / "skill" / "face_atlas",
        ):
            if candidate.is_dir():
                return candidate
    return Path(__file__).resolve().parents[2] / "skill" / "face_atlas"


SKILL_DIR = _resolve_skill_dir()
SKILL_MD = SKILL_DIR / "SKILL.md"

DEFAULT_DEPTH_MM = 0.5
MAX_DEPTH_MM = 6.0


def otsu_threshold(sample: np.ndarray, bins: int = 512) -> float:
    """Otsu threshold on a (sub-sampled) volume — separates medium/air from specimen."""
    flat = np.asarray(sample, dtype=np.float32).ravel()
    flat = flat[np.isfinite(flat)]
    if flat.size == 0:
        return -400.0
    lo, hi = np.percentile(flat, [0.2, 99.8])
    if not math.isfinite(lo) or not math.isfinite(hi) or hi - lo < 1e-6:
        return float(lo)
    hist, edges = np.histogram(flat, bins=bins, range=(float(lo), float(hi)))
    total = float(hist.sum())
    if total <= 0:
        return float(lo)
    p = hist.astype(np.float64) / total
    centers = (edges[:-1] + edges[1:]) * 0.5
    w0 = np.cumsum(p)
    w1 = 1.0 - w0
    mu = np.cumsum(p * centers)
    mu_total = mu[-1]
    denom = np.maximum(w0 * w1, 1e-12)
    sigma = (mu_total * w0 - mu) ** 2 / denom
    return float(centers[int(np.argmax(sigma))])


def shell_mask(data: np.ndarray, spacing: Tuple[float, float, float],
               depth_mm: float = DEFAULT_DEPTH_MM,
               threshold: Optional[float] = None,
               progress: ProgressFn = None) -> Tuple[np.ndarray, Dict]:
    """Return ``(shell, info)`` for the specimen surface shell.

    ``shell`` is a boolean array shaped like ``data`` (int16 HU, z-y-x).
    """
    data = np.asarray(data)
    depth_mm = float(max(0.05, min(MAX_DEPTH_MM, depth_mm)))
    step_mm = float(np.mean(spacing)) or 0.1
    iterations = int(max(1, round(depth_mm / step_mm)))

    if progress:
        progress(0.04, "计算 Otsu 阈值…")
    if threshold is None:
        stride = max(1, int(round((data.size / 4e6) ** (1.0 / 3.0))))
        threshold = otsu_threshold(data[::stride, ::stride, ::stride])

    if progress:
        progress(0.08, "构建标本掩膜…")
    mask = data > float(threshold)
    mask_fraction = float(mask.mean())

    eroded = mask
    for i in range(iterations):
        eroded = ndi.binary_erosion(eroded, iterations=1, border_value=0)
        if progress:
            progress(0.12 + 0.78 * (i + 1) / max(1, iterations),
                     f"向内腐蚀 {i + 1}/{iterations} 层…")
        if not eroded.any():
            break

    shell = np.logical_and(mask, np.logical_not(eroded))
    if progress:
        progress(0.93, "统计剥离体积…")

    voxel_mm3 = float(np.prod(np.asarray(spacing, dtype=float)))
    info = {
        "threshold_hu": round(float(threshold), 1),
        "depth_mm": round(depth_mm, 2),
        "iterations": iterations,
        "voxel_mm": round(step_mm, 4),
        "mask_fraction": round(mask_fraction * 100.0, 2),
        "shell_voxels": int(shell.sum()),
        "shell_volume_mm3": round(float(shell.sum()) * voxel_mm3, 1),
        "removed_fraction": round(float(shell.mean()) * 100.0, 2),
        "skill": "face-atlas · Stage 1a 表面壳剔除",
    }
    return shell, info
