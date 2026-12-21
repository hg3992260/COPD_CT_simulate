"""Background runner for the bundled ``face-atlas`` skill *pipeline* stages.

The viewer button only runs Stage 1a (surface shell).  The remaining stages are
file producers, so they run here as a real background job against the bundled
skill scripts:

    stage0_gmm.py     density stratification (BIC picks k, GMM + mode filter)
    pipeline_full.py  shell removal + soft-tissue texture subdivision + stats
    gen_html.py       self-contained ``报告.html``

The current case is exported to NIfTI first (block averaged so the skill gets a
sane voxel budget), then the three scripts run with the engine's interpreter.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

from . import scriptrun
from .skill import SKILL_DIR, otsu_threshold

SCRIPTS = SKILL_DIR / "scripts"
PROFILES = {
    "face": ("面部命名 c1–c5", SKILL_DIR / "profiles" / "face_muscle_zmy_v1.json"),
    "neutral": ("中性命名 D1–D5", SKILL_DIR / "profiles" / "density_neutral.json"),
}

STAGES = [
    ("export", "导出 NIfTI", 0, 6),
    ("stage0", "Stage 0 · 密度分层", 6, 38),
    ("stage1", "Stage 1 · 壳剔除 + 纹理细分", 38, 82),
    ("html", "生成报告", 82, 94),
    ("done", "汇总产物", 94, 100),
]


def _block_mean(data: np.ndarray, k: int, axis: int) -> np.ndarray:
    n = data.shape[axis] // k
    if n == 0:
        return data
    sl = [slice(None)] * data.ndim
    sl[axis] = slice(0, n * k)
    part = data[tuple(sl)]
    shape = list(part.shape)
    shape[axis:axis + 1] = [n, k]
    return part.reshape(shape).mean(axis=axis + 1)


def export_nifti(vol, path: Path, max_voxels: int = 50_000_000) -> Dict:
    """Write the working volume as NIfTI (x-fastest, like the skill expects)."""
    import nibabel as nib

    data = np.asarray(vol.data)                      # (nz, ny, nx)
    nz, ny, nx = data.shape
    sx, sy, sz = vol.spacing
    k = 1
    while k < 32:
        ok_vox = (nz // k) * (ny // k) * (nx // k) <= max(1, max_voxels)
        ok_mm = min(sx, sy, sz) * k >= 0.12
        if ok_vox and ok_mm:
            break
        k += 1

    block = data.astype(np.float32)
    if k > 1:
        block = _block_mean(block, k, 0)
        block = _block_mean(block, k, 1)
        block = _block_mean(block, k, 2)
    block = np.rint(block).astype(np.int16)
    arr = np.ascontiguousarray(block.transpose(2, 1, 0))   # (x, y, z)
    affine = np.diag([sx * k, sy * k, sz * k, 1.0])
    path.parent.mkdir(parents=True, exist_ok=True)
    nib.save(nib.Nifti1Image(arr, affine), str(path))
    return {
        "path": str(path),
        "shape": list(arr.shape),
        "spacing": [round(sx * k, 5), round(sy * k, 5), round(sz * k, 5)],
        "factor": k,
        "voxels": int(arr.size),
    }


class PipelineRunner:
    """One pipeline job at a time (stage scripts are CPU bound)."""

    def __init__(self, session) -> None:
        self.session = session
        self.lock = threading.RLock()
        self.proc: Optional[subprocess.Popen] = None
        self.thread: Optional[threading.Thread] = None
        self.reset()

    # ------------------------------------------------------------------ state
    def reset(self) -> None:
        with self.lock:
            self.running = False
            self.stage = "idle"
            self.pct = 0.0
            self.message = ""
            self.log: List[str] = []
            self.error = ""
            self.out_dir: Optional[Path] = None
            self.input_info: Dict = {}
            self.files: List[Dict] = []
            self.summary: Dict = {}
            self.profile = "face"
            self.max_voxels = 50_000_000
            self.started = 0.0
            self.finished = 0.0
            self.stop_requested = False

    def state(self) -> Dict:
        with self.lock:
            return {
                "running": self.running,
                "stage": self.stage,
                "pct": round(self.pct, 1),
                "message": self.message,
                "log": self.log[-70:],
                "error": self.error,
                "out_dir": str(self.out_dir) if self.out_dir else "",
                "input": dict(self.input_info),
                "files": list(self.files),
                "summary": dict(self.summary),
                "profile": self.profile,
                "started": self.started,
                "finished": self.finished,
                "profiles": [{"value": k, "label": v[0]} for k, v in PROFILES.items()],
                "stages": [{"id": s[0], "label": s[1]} for s in STAGES],
            }

    # ------------------------------------------------------------------ helpers
    def _log(self, text: str) -> None:
        line = str(text).rstrip()
        if not line:
            return
        with self.lock:
            self.log.append(line)
            if len(self.log) > 600:
                self.log = self.log[-600:]

    def _stage(self, stage_id: str, pct: float, message: str) -> None:
        with self.lock:
            self.stage = stage_id
            self.pct = max(self.pct, float(pct))
            self.message = message
        self.session.emit({"type": "skill_pipeline", "stage": stage_id, "pct": self.pct,
                           "message": message, "running": True})

    def _bounds(self, stage_id: str):
        for sid, _label, lo, hi in STAGES:
            if sid == stage_id:
                return lo, hi
        return 0, 100

    # ------------------------------------------------------------------- start
    def start(self, profile: str = "face", max_voxels: int = 50_000_000) -> Dict:
        with self.lock:
            if self.running:
                return {"started": False, "reason": "流水线正在运行"}
            vol = self.session.vol
            case = self.session.case
            if vol is None or case is None:
                return {"started": False, "reason": "请先加载样本"}
            self.reset()
            self.running = True
            self.profile = profile if profile in PROFILES else "face"
            self.max_voxels = int(max_voxels)
            self.started = time.time()
            cache = Path(self.session.cache_root) / case.id / "skill_out"
            self.out_dir = cache
        self.thread = threading.Thread(target=self._run, args=(vol, case, profile, max_voxels),
                                       name="skill-pipeline", daemon=True)
        self.thread.start()
        return {"started": True, "out_dir": str(self.out_dir)}

    def stop(self) -> Dict:
        with self.lock:
            self.stop_requested = True
            proc = self.proc
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except Exception:                                   # noqa: BLE001
                pass
        self._log("已请求停止")
        return {"ok": True}

    # --------------------------------------------------------------------- run
    def _exec(self, script: str, args: List[str], stage_id: str) -> None:
        if self.stop_requested:
            raise RuntimeError("用户中止")
        lo, hi = self._bounds(stage_id)
        self._log("$ " + script + " " + " ".join(args))
        env = {
            "PYTHONIOENCODING": "utf-8",
            "MPLBACKEND": "Agg",
            "FACE_ATLAS_ERODE_VOX": str(self._erode_vox),
        }
        self._stage(stage_id, lo + 1, self._label(stage_id))
        state = {"lines": 0}

        def on_line(line: str) -> None:
            state["lines"] += 1
            self._log(line)
            if state["lines"] % 6 == 0:
                pct = min(hi - 1, lo + 1 + (hi - lo - 2) * min(1.0, state["lines"] / 120.0))
                self._stage(stage_id, pct, self._label(stage_id))

        code = scriptrun.run(str(SCRIPTS / script), args,
                             cwd=str(SCRIPTS), env_extra=env, on_line=on_line)
        if self.stop_requested:
            raise RuntimeError("用户中止")
        if code != 0:
            raise RuntimeError(f"{script} 退出码 {code}")
        self._stage(stage_id, hi, f"{self._label(stage_id)} 完成")

    def _label(self, stage_id: str) -> str:
        for sid, label, _lo, _hi in STAGES:
            if sid == stage_id:
                return label
        return stage_id

    def resume(self) -> Dict:
        """Pick up artifacts of a previous run for the current case, if any."""
        case = self.session.case
        with self.lock:
            if self.running or case is None:
                return self.state()
            self.reset()
        out = Path(self.session.cache_root) / case.id / "skill_out"
        if out.is_dir():
            with self.lock:
                self.out_dir = out
            self._collect(out)
            with self.lock:
                if self.files:
                    self.stage = "done"
                    self.pct = 100.0
                    self.message = "已有产物（上次运行）"
                    self.finished = time.time()
        return self.state()
    def _run(self, vol, case, profile: str, max_voxels: int) -> None:
        try:
            out = self.out_dir
            out.mkdir(parents=True, exist_ok=True)
            self._stage("export", 1, "导出 NIfTI…")
            nii = out / "input.nii.gz"
            info = export_nifti(vol, nii, max_voxels)
            step = float(np.mean(info["spacing"]))
            self._erode_vox = int(max(1, round(0.5 / max(1e-6, step))))
            with self.lock:
                self.input_info = info
            self._log(f"导出 {info['shape']} @ {info['spacing']} mm · 降采样 1/{info['factor']}")
            self._stage("export", 6, f"NIfTI 导出完成 ({info['voxels'] / 1e6:.1f} M 体素)")

            sample = np.asarray(vol.data)
            stride = max(1, int(round((sample.size / 4e6) ** (1.0 / 3.0))))
            resin_hu = otsu_threshold(sample[::stride, ::stride, ::stride])
            self._log(f"Otsu 阈值 {resin_hu:.1f} HU（传给 --resin-hu）")

            self._exec("stage0_gmm.py", [str(nii), str(out), "--resin-hu", f"{resin_hu:.2f}"],
                       "stage0")
            labels0 = out / "labels_stage0.nii.gz"
            if not labels0.is_file():
                raise RuntimeError("stage0 未生成 labels_stage0.nii.gz")
            self._exec("pipeline_full.py",
                       [str(nii), str(labels0), str(out), "--profile", str(PROFILES[profile][1])],
                       "stage1")
            self._exec("gen_html.py", [str(out), case.name], "html")
            self._collect(out)
            self._stage("done", 100, "流水线完成")
            self._log("=== 完成 ===")
        except Exception as exc:                            # noqa: BLE001
            msg = str(exc)
            self._log(f"失败: {msg}")
            with self.lock:
                self.error = msg
                self.stage = "error"
                self.message = msg
        finally:
            with self.lock:
                self.running = False
                self.finished = time.time()
            self._record()
            self.session.emit({"type": "skill_pipeline", "running": False,
                               "stage": self.stage, "pct": self.pct,
                               "message": self.message})

    def _record(self) -> None:
        """Append this run to the processing history."""
        try:
            case = self.session.case
            stopped = "用户中止" in (self.error or "")
            status = "stopped" if stopped else ("ok" if not self.error else "error")
            files = list(self.files)
            self.session.history.append({
                "case_id": case.id if case else "",
                "case_name": case.name if case else "",
                "method": "pipeline",
                "label": f"分工况流水线 · {PROFILES.get(self.profile, PROFILES['face'])[0]}",
                "status": status,
                "duration_s": round((self.finished or time.time()) - (self.started or time.time()), 1),
                "params": {
                    "profile": self.profile,
                    "max_voxels": int(getattr(self, "max_voxels", 0)),
                    "input": dict(self.input_info),
                },
                "result": {
                    "files": len(files),
                    "report": any(f["kind"] == "html" for f in files),
                    "labels_mm3": (self.summary.get("pipeline", {}) or {}).get("A_shell", {}).get("vol_eroded_cm3"),
                },
                "out_dir": str(self.out_dir or ""),
                "files": files,
                "error": self.error,
            })
        except Exception:                                   # noqa: BLE001
            pass

    def _collect(self, out: Path) -> None:
        files = []
        for item in sorted(out.iterdir()):
            if not item.is_file():
                continue
            suffix = item.suffix.lower()
            kind = ("html" if suffix in (".html", ".htm") else
                    "image" if suffix in (".png", ".jpg", ".jpeg") else
                    "volume" if item.name.endswith(".nii.gz") else
                    "text" if suffix in (".json", ".ctbl", ".txt", ".csv") else "file")
            files.append({"name": item.name, "size": item.stat().st_size, "kind": kind})
        summary = {}
        for key, name in (("stage0", "stats_stage0.json"), ("pipeline", "pipeline_report.json")):
            path = out / name
            if path.is_file():
                try:
                    summary[key] = json.loads(path.read_text(encoding="utf-8"))
                except Exception:                           # noqa: BLE001
                    pass
        with self.lock:
            self.files = files
            self.summary = summary

    # ------------------------------------------------------------------ serving
    def read_file(self, name: str):
        with self.lock:
            out = self.out_dir
        if out is None or not name:
            return None, None
        return read_out_file(out, name)


def read_out_file(out: Path, name: str):
    """Read one artifact from an output directory (path-traversal safe)."""
    if not name:
        return None, None
    out = Path(out)
    target = (out / name).resolve()
    try:
        if not str(target).startswith(str(out.resolve())):
            return None, None
    except Exception:                                       # noqa: BLE001
        return None, None
    if not target.is_file():
        return None, None
    return target.read_bytes(), _mime(target.name)


def _mime(name: str) -> str:
    low = name.lower()
    if low.endswith(".html") or low.endswith(".htm"):
        return "text/html; charset=utf-8"
    if low.endswith(".json") or low.endswith(".ctbl"):
        return "application/json; charset=utf-8"
    if low.endswith(".png"):
        return "image/png"
    if low.endswith(".jpg") or low.endswith(".jpeg"):
        return "image/jpeg"
    if low.endswith(".nii.gz") or low.endswith(".nii"):
        return "application/gzip"
    if low.endswith(".txt") or low.endswith(".csv"):
        return "text/plain; charset=utf-8"
    return "application/octet-stream"
