"""Application state + RPC operations for the Face-Atlas engine.

All VTK work happens on a single dedicated thread (``_VTKWorker``) because
OpenGL contexts are thread affine on Windows; everything else (DICOM parsing,
numpy projections, JPEG encodes) runs on the HTTP/job threads.
"""

from __future__ import annotations

import collections
import json
import math
import os
import queue
import threading
import time
import traceback
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np

from . import dcm
from . import skill as skill_mod
from . import skillrun
from . import vgconvert
from . import mcp as mcp_mod
from . import memguard
from .history import HistoryStore
from .mpr import MPRView, auto_window, window_presets
from .presets import DEFAULT_PRESET, list_presets
from .tools import (OpState, VROp, compose_mask, mask_bbox,
                    shape_mask)
from .volume import Volume, fit_size
from .vr import VRView


class _VTKWorker:
    """Serialise all VTK interaction onto one thread."""

    def __init__(self) -> None:
        self._q: "queue.Queue" = queue.Queue()
        self._t = threading.Thread(target=self._loop, name="vtk-render", daemon=True)
        self._t.start()

    def _loop(self) -> None:
        while True:
            item = self._q.get()
            if item is None:
                return
            fn, box, done = item
            try:
                box["value"] = fn()
            except BaseException as exc:                       # noqa: BLE001
                box["error"] = exc
                box["trace"] = traceback.format_exc()
            finally:
                done.set()

    def call(self, fn: Callable, *args, timeout: float = 30.0):
        done = threading.Event()
        box: Dict = {}
        self._q.put((lambda: fn(*args), box, done))
        if not done.wait(timeout):
            raise TimeoutError("render thread timed out")
        if "error" in box:
            raise box["error"]
        return box.get("value")

    def stop(self) -> None:
        self._q.put(None)
        self._t.join(timeout=10)


class Session:
    def __init__(self, root: str, cache_root: str, max_display_dim: int = 1400,
                 vr_max_dim: int = 640, mem_budget_gb: float = 12.0) -> None:
        self.mem = memguard.MemoryBudget(mem_budget_gb)
        self.cache_notes: List[str] = []
        self.root = os.path.abspath(root)
        self.cache_root = os.path.abspath(cache_root)
        self.max_display_dim = int(max_display_dim)
        self.vr_max_dim = int(vr_max_dim)
        os.makedirs(self.cache_root, exist_ok=True)

        self.lock = threading.RLock()
        self.vtk = _VTKWorker()
        self.vr = self.vtk.call(VRView)
        self.mpr = MPRView()

        self.cases: List[dcm.CaseInfo] = []
        self.case: Optional[dcm.CaseInfo] = None
        self.vol: Optional[Volume] = None
        self.vr_vol: Optional[Volume] = None

        self.wl = {"center": 250.0, "width": 2500.0}
        self.crosshair = {"x": 0, "y": 0, "z": 0}
        self.crosshair_visible = True
        self.zoom = {"axial": 1.0, "coronal": 1.0, "sagittal": 1.0}
        self.pan = {"axial": [0.0, 0.0], "coronal": [0.0, 0.0], "sagittal": [0.0, 0.0]}
        self.ops = OpState()
        self.crop = {"enabled": False, "box": None, "size_mm": None, "origin_mm": None}
        self.tool = "none"
        self.cut_mode = "inside"
        self.brush_radius = 14.0
        self.preset = DEFAULT_PRESET
        self.vr_tf = {"offset": 0.0, "gain": 1.0}

        self.busy = {"active": False, "kind": "", "pct": 0.0, "text": ""}
        self.log: List[str] = []
        self.rev = 1
        self._camera: Dict = {}
        self.vr_frame = [900, 700]          # last rendered VR frame size (px)
        self._ops_mask = None               # cut/erase mask on the VR grid
        self.shell_mask = None              # face-atlas surface shell mask
        self.shell_info: Dict = {}
        self.shell_depth = 0.0
        # 分割掩膜（TotalSegmentator / 外部 npy）：clip 模式下掩膜外全部透明
        self.seg: Dict = {"mask": None, "path": None, "label": "", "invert": False,
                          "voxels": 0, "source_shape": None, "mode": "clip"}
        self.pipeline = skillrun.PipelineRunner(self)
        self.history = HistoryStore(self.cache_root)
        self.logs_dir = os.path.join(os.path.dirname(os.path.abspath(self.cache_root)), "logs")
        # 命名视角（VR 相机书签）：跟着工作区走，引擎重启后仍在
        self.views_path = os.path.join(os.path.dirname(self.logs_dir), "views.json")
        self.views: List[Dict] = self._load_views()
        self.mcp_log = collections.deque(maxlen=400)
        self.mcp = mcp_mod.MCPBridge(self)
        self.subscribers: List["queue.Queue"] = []
        self._sub_lock = threading.Lock()
        self._job_thread: Optional[threading.Thread] = None

    # ------------------------------------------------------------------ events
    def subscribe(self) -> "queue.Queue":
        q: "queue.Queue" = queue.Queue(maxsize=200)
        with self._sub_lock:
            self.subscribers.append(q)
        return q

    def unsubscribe(self, q: "queue.Queue") -> None:
        with self._sub_lock:
            if q in self.subscribers:
                self.subscribers.remove(q)

    def emit(self, payload: Dict) -> None:
        with self._sub_lock:
            dead = []
            for q in self.subscribers:
                try:
                    q.put_nowait(payload)
                except queue.Full:
                    dead.append(q)
            for q in dead:
                self.subscribers.remove(q)

    def add_log(self, text: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        entry = f"[{stamp}] {text}"
        with self.lock:
            self.log.append(entry)
            if len(self.log) > 200:
                self.log = self.log[-200:]
        self.emit({"type": "log", "text": entry})

    def touch(self) -> None:
        with self.lock:
            self.rev += 1

    def _progress(self, pct: float, text: str) -> None:
        with self.lock:
            self.busy = {"active": True, "kind": self.busy.get("kind", "load"),
                         "pct": round(float(pct) * 100.0, 1), "text": text}
        self.emit({"type": "progress", "pct": round(float(pct) * 100.0, 1), "text": text})

    def _set_busy(self, active: bool, kind: str = "", text: str = "", pct: float = 0.0) -> None:
        with self.lock:
            self.busy = {"active": active, "kind": kind, "pct": pct, "text": text}
        self.emit({"type": "busy", "active": active, "kind": kind, "text": text, "pct": pct})

    # ----------------------------------------------------------------- scanning
    def scan_cases(self, root: Optional[str] = None, background: bool = False) -> List[dcm.CaseInfo]:
        if root:
            self.root = os.path.abspath(root)

        def run() -> List[dcm.CaseInfo]:
            self._set_busy(True, "scan", "扫描样本目录…")
            t0 = time.time()
            try:
                found = dcm.find_cases(self.root)
            except Exception as exc:                            # noqa: BLE001
                self.add_log(f"扫描失败: {exc}")
                found = []
            try:
                vg_projects = dcm.find_vg_projects(self.root)
                found = found + vg_projects
                if vg_projects:
                    self.add_log(f"识别到 {len(vg_projects)} 个待转换的 VG 工程（.vag / .vgl+.raw）")
            except Exception as exc:                            # noqa: BLE001
                traceback.print_exc()
                self.add_log(f"VG 工程识别失败: {exc}")
            with self.lock:
                self.cases = found
                self.case = None
            self.add_log(f"发现 {len(found)} 个样本，用时 {time.time() - t0:.1f}s")
            self._set_busy(False)
            self.emit({"type": "state"})
            return found

        if not background:
            return run()
        with self.lock:
            if self._job_thread and self._job_thread.is_alive():
                return self.cases
            thread = threading.Thread(target=run, name="scan", daemon=True)
            self._job_thread = thread
            thread.start()
        return self.cases

    # --------------------------------------------------------------------- open
    def open_case(self, case_id: str) -> Dict:
        with self.lock:
            info = next((c for c in self.cases if c.id == case_id), None)
            if info is None:
                raise KeyError(f"unknown case {case_id!r}")
            if self.busy.get("active"):
                return {"started": False, "reason": "引擎忙"}
            self.busy = {"active": True, "kind": "load", "pct": 0.0, "text": "准备加载…"}

        converting = info.kind == "vg"

        def work() -> None:
            try:
                if converting:
                    self._convert_vg_case(info)
                else:
                    self._load_case(info)
            except Exception as exc:                            # noqa: BLE001
                traceback.print_exc()
                self.add_log(f"加载失败: {exc}")
                self._set_busy(False)
                self.emit({"type": "state"})

        threading.Thread(target=work, name="convert" if converting else "load",
                         daemon=True).start()
        return {"started": True, "case": info.id, "convert": converting}

    def _convert_vg_case(self, info: dcm.CaseInfo) -> None:
        """Run the bundled skill's vg_import.py, then load the produced series."""
        t0 = time.time()
        out = os.path.join(os.path.dirname(info.path), "_converted",
                           os.path.splitext(os.path.basename(info.path))[0])
        self._set_busy(True, "convert", f"转换 {info.name}…", 2.0)
        try:
            res = vgconvert.convert(info.path, out,
                                    progress=lambda pct, text: self._progress(pct, text),
                                    log=self.add_log)
            self._progress(0.97, "扫描转换结果…")
            series = dcm.find_cases(res["dicom_dir"])
            if not series:
                raise RuntimeError("转换完成但没有识别到 DICOM 序列")
            target = series[0]
            with self.lock:
                if not any(c.id == target.id for c in self.cases):
                    self.cases.append(target)
                self.history.append({
                    "case_id": target.id,
                    "case_name": f"{info.name} → {target.name}",
                    "method": "vg_convert",
                    "label": "VG 工程转换 (.vgl/.vag → DICOM)",
                    "status": "ok",
                    "duration_s": round(time.time() - t0, 1),
                    "params": {"source": info.path, "note": info.note, "out_dir": res["out_dir"]},
                    "result": {"slices": target.files, "dims": list(target.dims),
                               "spacing": list(target.spacing)},
                    "out_dir": res["out_dir"],
                    "files": [],
                })
            self.add_log(f"VG 转换完成：{target.name}（{target.files} 层）")
            self._set_busy(False)
            self._load_case(target)
        except Exception as exc:                                # noqa: BLE001
            self.add_log(f"VG 转换失败: {exc}")
            with self.lock:
                self.history.append({
                    "case_id": info.id,
                    "case_name": info.name,
                    "method": "vg_convert",
                    "label": "VG 工程转换 (.vgl/.vag → DICOM)",
                    "status": "error",
                    "duration_s": round(time.time() - t0, 1),
                    "params": {"source": info.path, "note": info.note},
                    "result": {"error": str(exc)},
                    "out_dir": out,
                    "files": [],
                })
            self._set_busy(True, "convert", f"转换失败: {exc}", 0.0)
            time.sleep(2.0)
            self._set_busy(False)
            self.emit({"type": "state"})

    def _load_case(self, info: dcm.CaseInfo) -> None:
        t0 = time.time()
        self._set_busy(True, "load", "读取缓存…", 1.0)

        # --- memory budget: pick the display grid size before allocating ----
        plan = self.mem.plan(info.dims, self.max_display_dim, 2.0,
                             self.mem.display_budget(), "display")
        max_dim_eff = max(64, int(math.ceil(max(info.dims) / float(plan.factor))))
        if plan.factor > plan.requested_k:
            note = (f"内存预算 {self.mem.total // memguard.GB} GB：显示体降采样 1/{plan.factor}"
                    f"（{plan.bytes_needed / memguard.MB:.0f} MB）")
            self.add_log(note)
            with self.lock:
                self.cache_notes = [note]
        else:
            with self.lock:
                self.cache_notes = []

        meta = dcm.read_cache_meta(self.cache_root, info.id)
        if meta and int(meta.get("max_dim") or 0) > max_dim_eff:
            self.add_log(f"缓存体超出内存预算（{meta.get('max_dim')} > {max_dim_eff}），重建…")
            try:
                vol_path, meta_path, _ = dcm.cache_paths(self.cache_root, info.id)
                for path in (vol_path, meta_path):
                    if os.path.isfile(path):
                        os.remove(path)
            except OSError:
                pass

        vol = dcm.load_cached(self.cache_root, info.id)
        if vol is None:
            self._progress(0.0, "构建显示体数据…")
            vol = dcm.build_display_volume(info, max_dim_eff, self._progress)
            self._progress(0.99, "写入缓存…")
            try:
                dcm.write_cache(self.cache_root, info, vol, max_dim_eff)
            except Exception as exc:                            # noqa: BLE001
                self.add_log(f"缓存写入失败: {exc}")
        else:
            self._progress(0.8, "缓存命中")

        self._progress(0.9, "准备渲染体…")
        vr_plan = self.mem.plan(vol.shape_zyx, self.vr_max_dim, 2.0,
                                self.mem.vr_budget(), "vr")
        vr_dim_eff = max(64, int(math.ceil(max(vol.shape_zyx) / float(vr_plan.factor))))
        vr_vol = vol.resample_vr(vr_dim_eff)
        self.vtk.call(self.vr.set_volume, vr_vol, timeout=120)

        with self.lock:
            self.case = info
            self.vol = vol
            self.vr_vol = vr_vol
            nz, ny, nx = vol.shape_zyx
            b = vol.stats.body_bbox
            if b[3] > b[0] and b[4] > b[1] and b[5] > b[2]:
                self.crosshair = {"x": (b[2] + b[5]) // 2, "y": (b[1] + b[4]) // 2, "z": (b[0] + b[3]) // 2}
            else:
                self.crosshair = {"x": nx // 2, "y": ny // 2, "z": nz // 2}
            self.crop = self.vtk.call(self.vr.reset_crop_box, timeout=30)
            self.vtk.call(lambda: self.vr.set_box_visible(False, False), timeout=20)
            self.ops.clear()
            self._ops_mask = None
            self.shell_mask = None
            self.shell_info = {}
            self.shell_depth = 0.0
            self.seg = {"mask": None, "path": None, "label": "", "invert": False,
                        "voxels": 0, "source_shape": None, "mode": "clip"}
            self._apply_deleted_combined()
            self.wl = self._auto_wl(vol)
            self.zoom = {k: 1.0 for k in self.zoom}
            self.pan = {k: [0.0, 0.0] for k in self.pan}
            self.tool = "none"
            self.vr_tf = {"offset": 0.0, "gain": 1.0}
            self.rev += 1
        elapsed = time.time() - t0
        self._sync_crosshair_to_vr()
        try:
            self.pipeline.resume()
        except Exception:
            traceback.print_exc()
        self._camera_now()
        self.add_log(f"已加载 {info.name} · 显示体 {vol.shape_zyx} · {elapsed:.1f}s")
        self._set_busy(False)
        self.emit({"type": "state"})

    def _auto_wl(self, vol: Volume) -> Dict[str, float]:
        c, w = auto_window(vol)
        return {"center": c, "width": w}

    def _crosshair_mm(self) -> Dict[str, float]:
        """十字线体素索引（显示体）→ 世界坐标 mm（VR 用的是同一套物理坐标）。"""
        vol = self.vol
        if vol is None:
            return {"x": 0.0, "y": 0.0, "z": 0.0}
        sx, sy, sz = vol.spacing
        return {"x": self.crosshair["x"] * sx,
                "y": self.crosshair["y"] * sy,
                "z": self.crosshair["z"] * sz}

    def _crosshair_vr_state(self) -> Dict:
        """VR 侧实际收到的十字线（mm），用于校验与 MPR 是否对齐。"""
        if self.vr_vol is None:
            return {"mm": [0.0, 0.0, 0.0], "visible": bool(self.crosshair_visible), "grid_shape": []}
        try:
            return self.vtk.call(self.vr.crosshair_state, timeout=20)
        except Exception:                                    # noqa: BLE001
            return {"mm": [0.0, 0.0, 0.0], "visible": bool(self.crosshair_visible), "grid_shape": []}

    def _sync_crosshair_to_vr(self) -> None:
        """把 MPR 十字线（显示体索引 → mm）和窗宽窗位同步到 VR 的三条指示线。"""
        if self.vr_vol is None:
            return
        pos = self._crosshair_mm()
        try:
            self.vtk.call(lambda: self.vr.set_crosshair(
                pos["x"], pos["y"], pos["z"],
                center=self.wl.get("center"), width=self.wl.get("width"),
                visible=self.crosshair_visible), timeout=20)
        except Exception:                                    # noqa: BLE001
            traceback.print_exc()

    def close_case(self) -> Dict:
        with self.lock:
            self.case = None
            self.vol = None
            self.vr_vol = None
            self.ops.clear()
            self.seg = {"mask": None, "path": None, "label": "", "invert": False,
                        "voxels": 0, "source_shape": None, "mode": "clip"}
            self.rev += 1
        try:
            self.vtk.call(lambda: self.vr.set_crosshair(0, 0, 0, visible=False), timeout=10)
        except Exception:                                    # noqa: BLE001
            pass
        self.emit({"type": "state"})
        return {"ok": True}

    # ------------------------------------------------------------------- frames
    def frame(self, pane: str, w: int, h: int, quality: int = 90) -> Tuple[bytes, str]:
        with self.lock:
            vol = self.vol
            if vol is None:
                raise RuntimeError("no case loaded")
            if pane == "vr":
                fw, fh = fit_size(w, h, 2400)
                data = self.vtk.call(lambda: self.vr.render_jpeg(fw, fh, quality), timeout=60)
                self.vr_frame = [fw, fh]      # what the client must map against
                return data, "image/jpeg"
            if pane not in ("axial", "coronal", "sagittal"):
                raise KeyError(pane)
            wl = dict(self.wl)
            cross = dict(self.crosshair)
            show = self.crosshair_visible
            zoom = self.zoom[pane]
            pan = tuple(self.pan[pane])
            data, _meta = self.mpr.render(vol, pane, w, h, wl, cross, show, zoom, pan, quality)
            return data, "image/jpeg"

    def mpr_meta(self, pane: str) -> Dict:
        with self.lock:
            if self.vol is None:
                raise RuntimeError("no case loaded")
            vol = self.vol
            index = int(self.crosshair["z"] if pane == "axial" else
                        self.crosshair["y"] if pane == "coronal" else self.crosshair["x"])
            counts = vol.counts()
            return {
                "axis": pane,
                "index": index,
                "count": counts[pane],
                "dims": list(vol.shape_zyx),
                "spacing": list(vol.spacing),
                "flip_row": vol.axis_labels(pane)[1],
            }

    def _camera_now(self) -> Dict:
        """Read the camera on the render thread and cache it for /api/state."""
        if self.vol is None:
            with self.lock:
                self._camera = {}
            return {}
        cam = self.vtk.call(self.vr.camera_state, timeout=20)
        with self.lock:
            self._camera = cam
        return cam

    # -------------------------------------------------------------------- state
    # --------------------------------------------------------------------- mcp
    def record_mcp(self, entry: Dict) -> None:
        with self.lock:
            self.mcp_log.append(dict(entry))
        self.emit({"type": "mcp", "call": dict(entry), "calls": len(self.mcp_log)})

    def mcp_log_snapshot(self, limit: int = 120) -> List[Dict]:
        with self.lock:
            return [dict(e) for e in list(self.mcp_log)[-limit:]]

    def mcp_state(self) -> Dict:
        with self.lock:
            log = [dict(e) for e in list(self.mcp_log)[-40:]]
            calls = len(self.mcp_log)
            last = log[-1]["t"] if log else 0.0
        return {
            "available": True,
            "endpoint": getattr(self, "mcp_endpoint", ""),
            "stdio": getattr(self, "mcp_stdio", ""),
            "tools": len(mcp_mod.TOOL_DEFS),
            "resources": len(mcp_mod.RESOURCES),
            "calls": calls,
            "last_call": last,
            "connected": bool(last) and (time.time() - last) < 20.0,
            "log": log,
        }

    # ------------------------------------------------------------------ memory
    def _mem_state(self) -> Dict:
        """Current RSS / budget / grid sizes, for the UI and MCP."""
        info = self.mem.describe()
        vol = self.vol
        if vol is not None:
            info["display_mb"] = round(float(vol.data.nbytes) / memguard.MB, 0)
            info["display_dims"] = list(vol.shape_zyx)
        vr = getattr(self, "vr_vol", None)
        if vr is not None:
            try:
                info["vr_mb"] = round(float(np.asarray(vr.data).nbytes) / memguard.MB, 0)
            except Exception:                               # noqa: BLE001
                pass
        info["notes"] = list(getattr(self, "cache_notes", []))
        return info

    def _check_mem(self, what: str) -> Optional[str]:
        """Refuse heavy work when the process is already near the RAM budget."""
        info = self.mem.describe()
        pct = float(info.get("usage_pct") or 0.0)
        if pct >= 92.0:
            msg = (f"内存已达 {info['rss_mb'] / 1024:.1f} GB / {info['budget_mb'] / 1024:.0f} GB，"
                   f"已跳过「{what}」；请关闭其它样本或降低分辨率")
            self.add_log(msg)
            return msg
        if pct >= 78.0:
            self.add_log(f"内存偏高：{info['rss_mb'] / 1024:.1f} GB / {info['budget_mb'] / 1024:.0f} GB（{what}）")
        return None

    def state(self) -> Dict:
        with self.lock:
            case = None
            if self.case is not None:
                case = self.case.as_dict()
                if self.vol is not None:
                    case["display_dims"] = list(self.vol.shape_zyx)
                    case["display_spacing"] = list(self.vol.spacing)
                    case["vr_dims"] = list(self.vr_vol.shape_zyx) if self.vr_vol else []
                    case["stats"] = self.vol.stats.as_dict()
            slices = {}
            if self.vol is not None:
                counts = self.vol.counts()
                for axis in ("axial", "coronal", "sagittal"):
                    key = {"axial": "z", "coronal": "y", "sagittal": "x"}[axis]
                    slices[axis] = {
                        "index": int(self.crosshair[key]),
                        "count": counts[axis],
                        "pos_mm": round(self.crosshair[key] * self.vol.spacing_for(axis), 2),
                        "extent_mm": round(counts[axis] * self.vol.spacing_for(axis), 2),
                    }
            return {
                "rev": self.rev,
                "time": time.strftime("%H:%M:%S"),
                "root": self.root,
                "cases": [c.as_dict() for c in self.cases],
                "case": case,
                "loaded": self.vol is not None,
                "wl": dict(self.wl),
                "crosshair": dict(self.crosshair),
                "crosshair_visible": self.crosshair_visible,
                "slices": slices,
                "vr": {
                    "preset": self.preset,
                    "tf": dict(self.vr_tf),
                    "tool": self.tool,
                    "cut_mode": self.cut_mode,
                    "brush_radius": self.brush_radius,
                    "crop": {**self._crop_with_units(), "visible": self.tool == "crop"},
                    "ops": {
                        "count": len(self.ops.ops),
                        "can_undo": self.ops.can_undo(),
                        "last": self.ops.ops[-1].kind if self.ops.ops else "",
                    },
                    "edits": self._edit_stats(),
                    "segmentation": self._seg_summary(),
                    "views": {
                        "count": len(self.views),
                        "latest": [v.get("name") for v in self.views[-5:]],
                    },
                    "camera": dict(self._camera),
                    "crosshair": dict(self.crosshair),
                    "crosshair_mm": self._crosshair_mm(),
                    "crosshair_vr": self._crosshair_vr_state(),
                    "crosshair_visible": self.crosshair_visible,
                },
                "mpr": {axis: {"zoom": self.zoom[axis], "pan": list(self.pan[axis])}
                        for axis in ("axial", "coronal", "sagittal")},
                "skill": self._skill_state(),
                "pipeline": self.pipeline.state(),
                "history": self.history.list(60),
                "mcp": self.mcp_state(),
                "mem": self._mem_state(),
                "busy": dict(self.busy),
                "log": self.log[-40:],
                "presets": {"vr": list_presets(), "window": window_presets()},
            }

    # --------------------------------------------------------------------- calls
    def call(self, op: str, args: Optional[Dict] = None) -> Dict:
        args = args or {}
        handler = getattr(self, f"op_{op}", None)
        if handler is None:
            raise KeyError(f"unknown op {op!r}")
        return handler(**args)

    def _require_volume(self) -> Volume:
        if self.vol is None:
            raise RuntimeError("no case loaded")
        return self.vol

    def op_ping(self) -> Dict:
        return {"pong": True, "time": time.time()}

    def op_set_root(self, root: str) -> Dict:
        self.scan_cases(root, background=False)
        return {"ok": True, "cases": len(self.cases)}

    def op_list_samples(self) -> Dict:
        with self.lock:
            return {"root": self.root, "cases": [c.as_dict() for c in self.cases]}

    def op_open_case(self, id: str) -> Dict:
        return self.open_case(id)

    def op_close_case(self) -> Dict:
        return self.close_case()

    def op_set_window(self, center: float, width: float) -> Dict:
        with self.lock:
            self.wl = {"center": round(float(center), 2), "width": round(max(1.0, float(width)), 2)}
            self.rev += 1
        self._sync_crosshair_to_vr()
        return {"wl": dict(self.wl)}

    def op_window_preset(self, name: str) -> Dict:
        for p in window_presets():
            if p["name"] == name:
                return self.op_set_window(p["center"], p["width"])
        if name == "auto" and self.vol is not None:
            return self.op_set_window(*self._auto_wl(self.vol).values())
        raise KeyError(name)

    def op_set_crosshair(self, x: Optional[int] = None, y: Optional[int] = None,
                         z: Optional[int] = None) -> Dict:
        vol = self._require_volume()
        nz, ny, nx = vol.shape_zyx
        with self.lock:
            self.crosshair = {
                "x": int(np.clip(x if x is not None else self.crosshair["x"], 0, nx - 1)),
                "y": int(np.clip(y if y is not None else self.crosshair["y"], 0, ny - 1)),
                "z": int(np.clip(z if z is not None else self.crosshair["z"], 0, nz - 1)),
            }
            self.rev += 1
            payload = {"crosshair": dict(self.crosshair)}
        self._sync_crosshair_to_vr()
        return payload

    def op_page(self, axis: str, delta: int) -> Dict:
        vol = self._require_volume()
        key = {"axial": "z", "coronal": "y", "sagittal": "x"}[axis]
        nz, ny, nx = vol.shape_zyx
        n = {"z": nz, "y": ny, "x": nx}[key]
        with self.lock:
            cur = int(self.crosshair[key])
            new = int(np.clip(cur + int(delta), 0, n - 1))
            self.crosshair[key] = new
            self.rev += 1
            payload = {"crosshair": dict(self.crosshair), "axis": axis, "index": new, "count": n}
        self._sync_crosshair_to_vr()
        return payload

    def op_crosshair_visible(self, visible: bool) -> Dict:
        with self.lock:
            self.crosshair_visible = bool(visible)
            self.rev += 1
        self._sync_crosshair_to_vr()
        return {"visible": self.crosshair_visible}

    def op_mpr_zoom(self, axis: str, factor: Optional[float] = None,
                    zoom: Optional[float] = None) -> Dict:
        with self.lock:
            cur = self.zoom[axis]
            new = float(zoom) if zoom is not None else cur * float(factor or 1.0)
            self.zoom[axis] = max(0.4, min(10.0, new))
            self.rev += 1
            return {"axis": axis, "zoom": self.zoom[axis]}

    def op_mpr_pan(self, axis: str, dx: float = 0.0, dy: float = 0.0) -> Dict:
        with self.lock:
            self.pan[axis] = [self.pan[axis][0] + float(dx), self.pan[axis][1] + float(dy)]
            self.rev += 1
            return {"axis": axis, "pan": list(self.pan[axis])}

    def op_mpr_reset(self, axis: Optional[str] = None) -> Dict:
        axes = [axis] if axis else list(self.zoom)
        with self.lock:
            for a in axes:
                self.zoom[a] = 1.0
                self.pan[a] = [0.0, 0.0]
            self.rev += 1
        return {"ok": True}

    def op_vr_preset(self, name: str) -> Dict:
        self._require_volume()
        self.vtk.call(lambda: self.vr.set_preset(name), timeout=30)
        with self.lock:
            self.preset = name
            self.vr_tf = {"offset": 0.0, "gain": 1.0}
            self.rev += 1
        return {"preset": name}

    def op_vr_tf(self, offset: Optional[float] = None,
                 gain: Optional[float] = None, reset: bool = False) -> Dict:
        """Slide / scale the VR transfer function (interactive TF tool)."""
        self._require_volume()
        if reset:
            state = self.vtk.call(lambda: self.vr.set_tf(0.0, 1.0), timeout=30)
        else:
            state = self.vtk.call(lambda: self.vr.set_tf(offset, gain), timeout=30)
        with self.lock:
            self.vr_tf = dict(state)
            self.rev += 1
        return {"tf": dict(self.vr_tf)}

    def op_vr_orbit(self, azimuth: float, elevation: float = 0.0) -> Dict:
        self.vtk.call(lambda: self.vr.orbit(azimuth, elevation), timeout=30)
        self._camera_now()
        self.touch()
        return {"ok": True}

    def op_vr_zoom(self, factor: float) -> Dict:
        self.vtk.call(lambda: self.vr.zoom(factor), timeout=30)
        self._camera_now()
        self.touch()
        return {"ok": True}

    def op_vr_pan(self, dx: float, dy: float) -> Dict:
        self.vtk.call(lambda: self.vr.pan(dx, dy), timeout=30)
        self._camera_now()
        self.touch()
        return {"ok": True}

    def op_vr_camera(self, position: Optional[List[float]] = None,
                     focal: Optional[List[float]] = None,
                     view_up: Optional[List[float]] = None,
                     distance: Optional[float] = None) -> Dict:
        """绝对设置 VR 相机（世界坐标 mm，只改传入的部分）。"""
        self._require_volume()
        self.vtk.call(lambda: self.vr.set_camera(position, focal, view_up, distance), timeout=30)
        cam = self._camera_now()
        self.touch()
        return {"camera": dict(cam)}

    # ------------------------------------------------------------- named views
    def _load_views(self) -> List[Dict]:
        try:
            with open(self.views_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            items = data.get("views") if isinstance(data, dict) else data
            if isinstance(items, list):
                return [v for v in items if isinstance(v, dict) and v.get("id")]
        except Exception:                                       # noqa: BLE001
            pass
        return []

    def _save_views(self) -> None:
        try:
            os.makedirs(os.path.dirname(self.views_path), exist_ok=True)
            tmp = self.views_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({"schema": "faceatlas.views/1", "updated": round(time.time(), 3),
                           "views": self.views}, fh, ensure_ascii=False, indent=1)
            os.replace(tmp, self.views_path)
        except Exception as exc:                                # noqa: BLE001
            self.add_log(f"视角保存失败: {exc}")

    def _find_view(self, id: Optional[str] = None, name: Optional[str] = None) -> Optional[Dict]:
        if id:
            hit = next((v for v in self.views if v.get("id") == id), None)
            if hit is not None:
                return hit
        if name:
            return next((v for v in self.views if v.get("name") == name), None)
        return None

    def op_view_save(self, name: Optional[str] = None, note: str = "") -> Dict:
        """把当前 VR 相机存成命名视角；同名覆盖。"""
        self._require_volume()
        cam = self._camera_now()
        with self.lock:
            existing = self._find_view(name=name) if name else None
            vid = existing["id"] if existing else f"view-{int(time.time() * 1000):x}"
            item = {
                "id": vid,
                "name": name or (existing or {}).get("name") or vid,
                "note": note or "",
                "saved_at": round(time.time(), 3),
                "case": self.case.name if self.case else None,
                "camera": dict(cam),
            }
            if existing is not None:
                existing.update(item)
            else:
                self.views.append(item)
            if len(self.views) > 60:
                del self.views[:-60]
            self._save_views()
            self.rev += 1
            return {"id": vid, "name": item["name"], "camera": item["camera"],
                    "count": len(self.views)}

    def op_view_restore(self, id: Optional[str] = None, name: Optional[str] = None) -> Dict:
        """按 id 或 name 还原 VR 相机。"""
        self._require_volume()
        with self.lock:
            view = self._find_view(id=id, name=name)
            if view is None:
                raise KeyError(f"未找到视角 {id or name!r}")
            cam = dict(view.get("camera") or {})
            label = view.get("name")
        self.vtk.call(lambda: self.vr.set_camera(
            position=cam.get("position"), focal=cam.get("focal"),
            view_up=cam.get("view_up"), distance=cam.get("distance")), timeout=30)
        now = self._camera_now()
        self.touch()
        return {"restored": view["id"], "name": label, "camera": dict(now)}

    def op_view_list(self) -> Dict:
        with self.lock:
            return {
                "count": len(self.views),
                "views": [{
                    "id": v["id"], "name": v.get("name"), "note": v.get("note", ""),
                    "saved_at": v.get("saved_at"), "case": v.get("case"),
                    "camera": v.get("camera"),
                } for v in self.views],
            }

    def op_view_delete(self, id: Optional[str] = None, name: Optional[str] = None) -> Dict:
        with self.lock:
            view = self._find_view(id=id, name=name)
            if view is None:
                return {"deleted": False, "reason": "未找到视角"}
            self.views.remove(view)
            self._save_views()
            self.rev += 1
            return {"deleted": True, "id": view["id"], "count": len(self.views)}

    def op_vr_reset(self) -> Dict:
        self.vtk.call(self.vr.reset_camera, timeout=30)
        self._camera_now()
        self.touch()
        return {"ok": True}

    def _seg_delete_mask(self):
        """分割掩膜 → “要删除”的体素（clip 模式：掩膜外删除；invert：掩膜内删除）。"""
        mask = self.seg.get("mask")
        if mask is None:
            return None
        return mask if self.seg.get("invert") else np.logical_not(mask)

    def _apply_deleted_combined(self) -> None:
        """Render mask = cut/erase edits ∪ face-atlas surface shell ∪ 分割掩膜外。"""
        ops = self._ops_mask
        shell = self.shell_mask
        seg = self._seg_delete_mask()
        parts = [m for m in (ops, shell, seg) if m is not None]
        if not parts:
            combined = None
        elif len(parts) == 1:
            combined = parts[0]
        else:
            combined = parts[0]
            for m in parts[1:]:
                combined = np.logical_or(combined, m)
        self.vtk.call(lambda: self.vr.apply_deleted(combined), timeout=180)
    def op_vr_tool(self, tool: str, mode: Optional[str] = None,
                   radius: Optional[float] = None) -> Dict:
        with self.lock:
            if tool in ("none", "cut", "erase", "tf", "crop"):
                self.tool = tool
            if mode in ("inside", "outside"):
                self.cut_mode = mode
            if radius is not None:
                self.brush_radius = float(radius)
            self.rev += 1
        self._sync_crop_box_visibility()
        return {"tool": self.tool, "cut_mode": self.cut_mode,
                "brush_radius": self.brush_radius}

    def _sync_crop_box_visibility(self) -> None:
        show = self.tool == "crop"
        if not show and self.crop.get("hover"):
            self.vtk.call(lambda: self.vr.set_crop_hover(None), timeout=20)
        faces = show
        self.vtk.call(lambda: self.vr.set_box_visible(show, faces), timeout=20)
        state = self.vtk.call(self.vr.crop_state, timeout=20)
        with self.lock:
            self.crop = dict(state)

    def _crop_payload(self, hover: Optional[Dict] = None) -> Dict:
        """Crop state plus the handle screen positions for the last VR frame.

        The UI keeps these to hit-test handles locally, which stays instant even
        when the VR pane is maximised (a round trip per press would be lost).
        """
        with self.lock:
            frame = list(self.vr_frame)
            crop = self._crop_with_units()
        handles = self.vtk.call(
            lambda: self.vr.crop_handles(int(frame[0]), int(frame[1])), timeout=20)
        payload = {"crop": crop, "handles": handles, "frame": frame}
        if hover is not None:
            payload["hover"] = hover
        return payload

    def _crop_with_units(self) -> Dict:
        """裁剪框补上体素坐标：VR 工作格 + 显示体（MPR / 十字线用的那套索引）。

        ``box_voxel`` 是 VR 工作格索引（box_mm / vr_spacing）；
        ``box_display_voxel`` 按两套网格的物理范围等比映射到显示体索引，
        这样 0=起点、最大值=最后一层，和 MPR 翻页的 index 对得上。
        """
        crop = dict(self.crop)
        box = crop.get("box")
        vr = self.vr_vol
        disp = self.vol
        if not box or vr is None or disp is None:
            return crop
        vs = vr.spacing
        ds = disp.spacing
        nz, ny, nx = disp.shape_zyx
        disp_max = [nx - 1, ny - 1, nz - 1]
        vr_ext = [(vr.shape_zyx[2] - 1) * vs[0], (vr.shape_zyx[1] - 1) * vs[1],
                  (vr.shape_zyx[0] - 1) * vs[2]]
        crop["box_voxel"] = [round(box[i] / vs[i % 3], 2) for i in range(6)]
        crop["box_display_voxel"] = [
            round(box[i] * (disp_max[i % 3] / vr_ext[i % 3]), 1) if vr_ext[i % 3] else 0.0
            for i in range(6)
        ]
        crop["extent_mm"] = [round((nx - 1) * ds[0], 2), round((ny - 1) * ds[1], 2),
                             round((nz - 1) * ds[2], 2)]
        crop["spacing_mm"] = [round(float(v), 4) for v in ds]
        crop["vr_spacing_mm"] = [round(float(v), 4) for v in vs]
        crop["vr_extent_mm"] = [round(v, 3) for v in vr_ext]
        return crop

    def _edit_stats(self) -> Dict:
        """累计删除范围（体素数 + 包围盒），供 agent 审计。"""
        mask = self._ops_mask
        vr = self.vr_vol
        if mask is None or vr is None:
            return {"ops": len(self.ops.ops), "voxels": 0, "bbox_voxel": None, "bbox_mm": None}
        bbox_voxel, bbox_mm = mask_bbox(mask, vr.spacing)
        return {"ops": len(self.ops.ops), "voxels": int(mask.sum()),
                "bbox_voxel": bbox_voxel, "bbox_mm": bbox_mm}

    def op_vr_crop(self, reset: bool = False, box: Optional[List[float]] = None,
                   unit: str = "mm") -> Dict:
        """设置 / 重置六面体裁剪框。

        ``unit="mm"``（默认）时 box = [x0,y0,z0,x1,y1,z1] 世界坐标毫米；
        ``unit="voxel"`` 时按**显示体**体素索引给（与 MPR / 十字线同一套坐标）。
        """
        self._require_volume()
        if box is not None and str(unit).lower().startswith("vox"):
            vr = self.vr_vol
            if vr is not None:
                vs = vr.spacing
                nz, ny, nx = self.vol.shape_zyx
                disp_max = [nx - 1, ny - 1, nz - 1]
                vr_ext = [(vr.shape_zyx[2] - 1) * vs[0], (vr.shape_zyx[1] - 1) * vs[1],
                          (vr.shape_zyx[0] - 1) * vs[2]]
                box = [float(box[i]) * (vr_ext[i % 3] / disp_max[i % 3]) for i in range(6)]
        if reset or box is None:
            crop = self.vtk.call(self.vr.reset_crop_box, timeout=30)
        else:
            crop = self.vtk.call(lambda: self.vr.set_crop_box(box), timeout=30)
        with self.lock:
            self.crop = dict(crop)
            self.rev += 1
        self._sync_crop_box_visibility()
        return self._crop_payload()

    def op_vr_crop_hit(self, x: float, y: float, ref_w: int, ref_h: int) -> Dict:
        """Pick the crop handle nearest to the frame pixel (x, y)."""
        self._require_volume()
        hit = self.vtk.call(lambda: self.vr.crop_hit(x, y, ref_w, ref_h), timeout=20)
        return {"hit": hit}

    def op_vr_crop_handles(self, ref_w: int, ref_h: int) -> Dict:
        """裁剪框读数（含体素坐标）+ 六个面手柄的屏幕坐标。"""
        self._require_volume()
        with self.lock:
            pending = dict(self.crop)
        state = self.vtk.call(self.vr.crop_state, timeout=20)
        with self.lock:
            self.crop = dict(state)
            crop = self._crop_with_units()
        if pending.get("hover") is not None:
            crop["hover"] = pending["hover"]
        handles = self.vtk.call(lambda: self.vr.crop_handles(ref_w, ref_h), timeout=20)
        return {"crop": crop, "handles": handles, "frame": [int(ref_w), int(ref_h)]}

    def op_vr_crop_hover(self, x: Optional[float] = None, y: Optional[float] = None,
                         ref_w: Optional[int] = None, ref_h: Optional[int] = None) -> Dict:
        self._require_volume()
        if x is None or y is None:
            crop = self.vtk.call(lambda: self.vr.set_crop_hover(None), timeout=20)
            hover = None
        else:
            hit = self.vtk.call(lambda: self.vr.crop_hit(x, y, ref_w, ref_h), timeout=20)
            crop = self.vtk.call(lambda: self.vr.set_crop_hover(hit), timeout=20)
            hover = hit
        with self.lock:
            self.crop = dict(crop)
        return self._crop_payload(hover=hover)

    def op_vr_crop_drag(self, x: float, y: float, ref_w: int, ref_h: int,
                        axis: str, side: str) -> Dict:
        """Slide one crop face along its axis to follow the mouse."""
        self._require_volume()
        crop = self.vtk.call(
            lambda: self.vr.crop_drag(x, y, ref_w, ref_h, axis, side), timeout=30)
        with self.lock:
            self.crop = dict(crop)
            self.rev += 1
        self._sync_crop_box_visibility()
        return self._crop_payload()

    # ---------------------------------------------------------------- editing ops
    # ------------------------------------------------------------- skill bridge
    def _skill_state(self) -> Dict:
        return {
            "active": self.shell_mask is not None,
            "depth_mm": round(float(self.shell_depth), 2),
            "info": dict(self.shell_info),
            "bundled": skill_mod.SKILL_DIR.is_dir(),
            "skill_md": str(skill_mod.SKILL_MD),
            "defaults": {"depth_mm": skill_mod.DEFAULT_DEPTH_MM, "max_depth_mm": skill_mod.MAX_DEPTH_MM},
        }

    def op_skill_pipeline_start(self, profile: str = "face",
                                max_voxels: int = 50_000_000) -> Dict:
        """Run the remaining face-atlas stages (stage0 / stage1 / HTML report)."""
        self._require_volume()
        blocked = self._check_mem("分工况流水线")
        if blocked:
            return {"started": False, "reason": blocked}
        allowed = self.mem.pipeline_voxels()
        capped = min(int(max_voxels), allowed)
        if capped < int(max_voxels):
            self.add_log(f"内存预算：流水线输入限制为 {capped / 1e6:.1f} M 体素")
        return self.pipeline.start(profile=profile, max_voxels=capped)

    def op_skill_pipeline_stop(self) -> Dict:
        return self.pipeline.stop()

    def skill_file(self, name: str, record_id: str = ""):
        """Serve an artifact: from a history record, else from the live run."""
        if record_id:
            rec = self.history.get(record_id)
            if not rec or not rec.get("out_dir"):
                return None, None
            return skillrun.read_out_file(skillrun.Path(rec["out_dir"]), name)
        return self.pipeline.read_file(name)

    def op_skill_history(self, limit: int = 200) -> Dict:
        return {"history": self.history.list(int(limit))}

    def op_skill_history_get(self, id: str) -> Dict:
        return {"record": self.history.get(str(id))}
    def op_skill_pipeline_state(self) -> Dict:
        return self.pipeline.state()
    def op_skill_strip(self, depth_mm: Optional[float] = None, reset: bool = False) -> Dict:
        """Run the bundled face-atlas Stage 1a: strip the specimen's surface shell."""
        self._require_volume()
        vr_vol = self.vr_vol
        if vr_vol is None:
            raise RuntimeError("no volume")

        if reset or (depth_mm is not None and float(depth_mm) <= 0.0):
            with self.lock:
                self.shell_mask = None
                self.shell_info = {}
                self.shell_depth = 0.0
                self.rev += 1
            self._apply_deleted_combined()
            self.add_log("面壳剥离已撤销")
            self.emit({"type": "state"})
            return {"skill": self._skill_state()}

        if self.busy.get("active"):
            return {"started": False, "reason": "引擎忙"}
        depth = float(depth_mm) if depth_mm is not None else float(skill_mod.DEFAULT_DEPTH_MM)
        t0 = time.time()
        self._set_busy(True, "skill", "面壳剥离：准备…", 0.0)
        try:
            shell, info = skill_mod.shell_mask(
                vr_vol.data, vr_vol.spacing, depth_mm=depth,
                progress=lambda f, text: self._progress(f, text))
            with self.lock:
                self.shell_mask = shell
                self.shell_info = dict(info)
                self.shell_depth = float(info["depth_mm"])
                self.rev += 1
            self._progress(0.96, "刷新体渲染…")
            self._apply_deleted_combined()
            self.add_log(
                f"面壳剥离 {info['depth_mm']} mm · 阈值 {info['threshold_hu']} HU · "
                f"去除 {info['shell_volume_mm3']} mm³ ({info['removed_fraction']}%) · "
                f"{time.time() - t0:.1f}s")
            case = self.case
            self.history.append({
                "case_id": case.id if case else "",
                "case_name": case.name if case else "",
                "method": "shell_strip",
                "label": f"面壳剥离 {info['depth_mm']} mm",
                "status": "ok",
                "duration_s": round(time.time() - t0, 2),
                "params": {
                    "depth_mm": info["depth_mm"],
                    "iterations": info["iterations"],
                    "threshold_hu": info["threshold_hu"],
                    "erode_vox": info["iterations"],
                },
                "result": {
                    "shell_volume_mm3": info["shell_volume_mm3"],
                    "removed_fraction": info["removed_fraction"],
                    "shell_voxels": info["shell_voxels"],
                },
                "out_dir": "",
                "files": [],
            })
        finally:
            self._set_busy(False)
            self.emit({"type": "state"})
        return {"skill": self._skill_state()}
    def op_vr_cut(self, points: Optional[List[List[float]]] = None,
                  ref_w: int = 0, ref_h: int = 0,
                  mode: Optional[str] = None, box: Optional[List[float]] = None) -> Dict:
        """屏幕多边形切割；给 box（mm，[x0,y0,z0,x1,y1,z1]）则按世界坐标盒切割。"""
        self._require_volume()
        mode = mode or self.cut_mode or "inside"
        if box is not None:
            op = VROp(kind="cut", mode=mode,
                      box=[float(v) for v in box],
                      label="切割（盒）" if mode == "inside" else "反向切割（盒）")
            return self._apply_op(op, "cut")
        if not points:
            raise ValueError("cut 需要 points（屏幕多边形）或 box（世界坐标 mm）")
        if not ref_w or not ref_h:
            with self.lock:
                ref_w, ref_h = int(self.vr_frame[0]), int(self.vr_frame[1])
        matrix = self.vtk.call(lambda: self.vr.composite_matrix(int(ref_w), int(ref_h)), timeout=20)
        op = VROp(kind="cut", mode=mode, points=[[float(p[0]), float(p[1])] for p in points],
                  ref_w=int(ref_w), ref_h=int(ref_h), matrix=matrix.tolist(),
                  label="切割" if mode == "inside" else "反向切割")
        return self._apply_op(op, "cut")

    def op_vr_erase(self, points: Optional[List[List[float]]] = None,
                    ref_w: int = 0, ref_h: int = 0,
                    radius: Optional[float] = None,
                    box: Optional[List[float]] = None,
                    sphere: Optional[List[float]] = None) -> Dict:
        """屏幕笔刷擦除；给 box / sphere（世界坐标 mm）则按几何体擦除。"""
        self._require_volume()
        if box is not None:
            op = VROp(kind="erase", mode="inside", box=[float(v) for v in box], label="擦除（盒）")
            return self._apply_op(op, "erase")
        if sphere is not None:
            op = VROp(kind="erase", mode="inside",
                      sphere=[float(v) for v in sphere], label="擦除（球）")
            return self._apply_op(op, "erase")
        if not points:
            raise ValueError("erase 需要 points（笔刷路径）、box 或 sphere（世界坐标 mm）")
        r = float(radius if radius is not None else self.brush_radius)
        if not ref_w or not ref_h:
            with self.lock:
                ref_w, ref_h = int(self.vr_frame[0]), int(self.vr_frame[1])
        matrix = self.vtk.call(lambda: self.vr.composite_matrix(int(ref_w), int(ref_h)), timeout=20)
        op = VROp(kind="erase", mode="inside", points=[[float(p[0]), float(p[1])] for p in points],
                  ref_w=int(ref_w), ref_h=int(ref_h), matrix=matrix.tolist(), radius=r,
                  label=f"擦除 r={r:.0f}px")
        return self._apply_op(op, "erase")

    def _apply_op(self, op: VROp, kind: str) -> Dict:
        blocked = self._check_mem(kind)
        if blocked:
            return {"started": False, "reason": blocked}
        with self.lock:
            if self.busy.get("active"):
                return {"started": False, "reason": "引擎忙"}
            self.busy = {"active": True, "kind": kind, "pct": 0.0, "text": "计算编辑区域…"}
        self.emit({"type": "busy", "active": True, "kind": kind, "text": "计算编辑区域…", "pct": 0})

        def work() -> None:
            try:
                ops = list(self.ops.ops) + [op]
                vr_vol = self.vr_vol
                if vr_vol is None:
                    raise RuntimeError("no volume")
                t0 = time.time()
                prev = self._ops_mask
                mask = compose_mask(ops, vr_vol.shape_zyx, vr_vol.spacing,
                                    progress=lambda f: self._progress(f, "投影体素…"))
                # 本次操作新增删除的体素 + 包围盒（供 agent 读回范围）
                if mask is not None:
                    new = mask if prev is None else np.logical_and(mask, np.logical_not(prev))
                    bbox_voxel, bbox_mm = mask_bbox(new, vr_vol.spacing)
                    op.voxels = int(new.sum())
                    op.bbox_voxel = bbox_voxel
                    op.bbox_mm = bbox_mm
                self._progress(0.95, "刷新体渲染…")
                with self.lock:
                    self._ops_mask = mask
                self._apply_deleted_combined()
                with self.lock:
                    self.ops.push(op)
                    self.rev += 1
                dt = time.time() - t0
                self.add_log(f"{op.label}: 删除 {op.voxels} 体素，用时 {dt:.1f}s")
            except Exception as exc:                            # noqa: BLE001
                traceback.print_exc()
                self.add_log(f"编辑失败: {exc}")
            finally:
                self._set_busy(False)
                self.emit({"type": "state"})

        threading.Thread(target=work, name="edit", daemon=True).start()
        return {"started": True}

    def op_vr_undo(self) -> Dict:
        with self.lock:
            if not self.ops.ops:
                return {"started": False, "reason": "没有可撤销的操作"}
            self.busy = {"active": True, "kind": "undo", "pct": 0.0, "text": "撤销…"}

        def work() -> None:
            try:
                with self.lock:
                    if not self.ops.ops:
                        return
                    self.ops.pop()
                    ops = list(self.ops.ops)
                vr_vol = self.vr_vol
                mask = compose_mask(ops, vr_vol.shape_zyx, vr_vol.spacing) if ops else None
                with self.lock:
                    self._ops_mask = mask
                self._apply_deleted_combined()
                with self.lock:
                    self.rev += 1
                self.add_log(f"撤销一步，剩余 {len(ops)} 步")
            except Exception as exc:                            # noqa: BLE001
                traceback.print_exc()
                self.add_log(f"撤销失败: {exc}")
            finally:
                self._set_busy(False)
                self.emit({"type": "state"})

        threading.Thread(target=work, name="undo", daemon=True).start()
        return {"started": True}

    def op_vr_clear_edits(self) -> Dict:
        with self.lock:
            self.ops.clear()
            self._ops_mask = None
        self._apply_deleted_combined()
        with self.lock:
            self.rev += 1
        self.add_log("已清除全部编辑")
        self.emit({"type": "state"})
        return {"ok": True}

    # ------------------------------------------------------------ segmentation
    def _seg_summary(self) -> Dict:
        seg = self.seg
        vr = self.vr_vol
        return {
            "applied": seg.get("mask") is not None,
            "path": seg.get("path"),
            "label": seg.get("label") or "",
            "invert": bool(seg.get("invert")),
            "mode": seg.get("mode") or "clip",
            "voxels": int(seg.get("voxels") or 0),
            "source_shape": seg.get("source_shape"),
            "grid_shape": list(vr.shape_zyx) if vr is not None else [],
            "rule": "clip: 掩膜外透明；invert=true 时掩膜内透明",
        }

    def op_segmentation_set(self, mask_path: Optional[str] = None,
                            mask_b64: Optional[str] = None,
                            label: str = "", invert: bool = False) -> Dict:
        """挂一个分割掩膜（.npy，3D），clip 模式下掩膜外全部透明。"""
        vr = self.vr_vol
        if vr is None:
            raise RuntimeError("no case loaded")
        arr = None
        if mask_path:
            arr = np.load(os.path.expanduser(str(mask_path)), allow_pickle=False)
        elif mask_b64:
            import base64
            import io as _io
            arr = np.load(_io.BytesIO(base64.b64decode(mask_b64)), allow_pickle=False)
        else:
            raise ValueError("需要 mask_path（.npy）或 mask_b64")
        arr = np.asarray(arr)
        if arr.ndim != 3:
            raise ValueError(f"掩膜需要 3D 数组，实际 {arr.shape}")
        shape = vr.shape_zyx
        src_shape = list(arr.shape)
        if arr.shape != shape:
            idx = [np.clip((np.arange(n) * arr.shape[i] / float(n)).astype(np.int16),
                           0, arr.shape[i] - 1) for i, n in enumerate(shape)]
            arr = arr[np.ix_(*idx)]
        mask = np.ascontiguousarray(arr > 0)
        vox = int(mask.sum())
        with self.lock:
            self.seg = {"mask": mask, "path": mask_path, "label": label,
                        "invert": bool(invert), "voxels": vox,
                        "source_shape": src_shape, "mode": "clip"}
            self.rev += 1
        self._apply_deleted_combined()
        self.add_log(f"分割掩膜已挂载：{label or os.path.basename(str(mask_path or 'b64'))} · {vox} 体素")
        self.emit({"type": "state"})
        return {"segmentation": self._seg_summary()}

    def op_segmentation_clear(self) -> Dict:
        with self.lock:
            self.seg = {"mask": None, "path": None, "label": "", "invert": False,
                        "voxels": 0, "source_shape": None, "mode": "clip"}
            self.rev += 1
        self._apply_deleted_combined()
        self.add_log("已清除分割掩膜")
        self.emit({"type": "state"})
        return {"segmentation": self._seg_summary()}

    def op_segmentation_state(self) -> Dict:
        return {"segmentation": self._seg_summary()}

    def op_thumbnail(self, id: str) -> Dict:
        with self.lock:
            info = next((c for c in self.cases if c.id == id), None)
        if info is None:
            raise KeyError(id)
        _, _, thumb = dcm.cache_paths(self.cache_root, info.id)
        if not os.path.isfile(thumb):
            dcm.make_thumbnail(info, thumb)
        return {"path": thumb if os.path.isfile(thumb) else ""}

    def shutdown(self) -> None:
        if not self.vtk._t.is_alive():
            return
        def release():
            # Windows OpenGL must release resources on the rendering thread.
            view = self.vr
            self.vr = None
            view.w2i.SetInput(None)
            view.rw.Finalize()
            view.rw.RemoveRenderer(view.cross_renderer)
            view.rw.RemoveRenderer(view.renderer)
        try:
            self.vtk.call(release)
        finally:
            self.vtk.stop()
