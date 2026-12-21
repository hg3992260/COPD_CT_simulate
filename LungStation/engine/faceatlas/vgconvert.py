"""``.vag`` / ``.vgl`` + ``.raw`` → DICOM, using the bundled face-atlas skill.

The conversion is *not* re-implemented here: we shell out to the skill's own
``scripts/vg_import.py`` (auto-detect + five gates + HU calibration) so the
viewer and the skill always agree on the numbers.

    python vg_import.py <case.vag | case.vgl> --out <out_dir> --to both
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional

from . import scriptrun
from .dcm import _looks_like_dicom
from .skill import SKILL_DIR

VG_SCRIPT = SKILL_DIR / "scripts" / "vg_import.py"

ProgressFn = Optional[Callable[[float, str], None]]
LogFn = Optional[Callable[[str], None]]

# keyword → (progress, human text) heuristics for the script's stdout
STEPS = [
    ("判断输入", 0.10, "判断输入类型…"),
    ("校验", 0.22, "校验尺寸/轴序/间距…"),
    ("标定", 0.32, "估算 HU 标定…"),
    ("NIfTI", 0.48, "写 NIfTI…"),
    ("DICOM", 0.68, "写 DICOM 序列…"),
    ("回读", 0.88, "回读校验…"),
    ("完成", 0.96, "收尾…"),
]


def _find_dicom_dir(out: Path) -> Optional[Path]:
    """Locate the DICOM series the script just wrote."""
    candidates: List[Path] = []
    preferred = out / "dicom"
    if preferred.is_dir():
        candidates.append(preferred)
    for dirpath, _dirnames, filenames in os.walk(out):
        path = Path(dirpath)
        if path in candidates:
            continue
        if any(f.lower().endswith(".dcm") for f in filenames):
            candidates.append(path)
    for path in candidates:
        files = [f for f in path.iterdir() if f.is_file()]
        if files and _looks_like_dicom(str(files[0])):
            return path
    for path in candidates:
        if any(f.is_file() for f in path.iterdir()):
            return path
    return None


def convert(source: str, out_dir: str, progress: ProgressFn = None,
            log: LogFn = None, limit_z: Optional[int] = None,
            timeout: float = 3600.0) -> Dict:
    """Convert one VG project; returns ``{dicom_dir, out_dir, lines, seconds}``."""
    if not VG_SCRIPT.is_file():
        raise RuntimeError(f"技能脚本缺失: {VG_SCRIPT}")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(VG_SCRIPT), str(source), "--out", str(out), "--to", "both"]
    if limit_z:
        cmd += ["--limit-z", str(int(limit_z))]

    if log:
        log(f"VG 转换: {Path(source).name} → {out}")
        log("$ vg_import.py " + " ".join(cmd[2:]))
    if progress:
        progress(0.04, "启动技能转换脚本…")

    state = {"lines": 0, "pct": 0.04}

    def on_line(line: str) -> None:
        state["lines"] += 1
        if log:
            log(line)
        for keyword, pct, text in STEPS:
            if keyword in line and pct > state["pct"]:
                state["pct"] = pct
                if progress:
                    progress(pct, text)
                break
        else:
            if progress and state["pct"] < 0.9 and state["lines"] % 25 == 0:
                nxt = next((p for _k, p, _t in STEPS if p > state["pct"]), 0.9)
                state["pct"] = min(nxt - 0.01, state["pct"] + 0.01)
                progress(state["pct"], line[:60])

    code = scriptrun.run(str(VG_SCRIPT), cmd[2:], cwd=str(VG_SCRIPT.parent),
                         env_extra={"PYTHONIOENCODING": "utf-8"}, on_line=on_line)
    if code != 0:
        raise RuntimeError(f"vg_import.py 退出码 {code}（见日志）")

    if progress:
        progress(0.94, "定位 DICOM 序列…")
    dicom_dir = _find_dicom_dir(out)
    if dicom_dir is None:
        raise RuntimeError("转换完成但没有找到 DICOM 序列")
    seconds = time.time() - t0
    if progress:
        progress(0.98, "转换完成")
    if log:
        log(f"转换完成：{dicom_dir}（{seconds:.1f}s）")
    return {"dicom_dir": str(dicom_dir), "out_dir": str(out), "lines": lines,
            "seconds": round(seconds, 1)}
