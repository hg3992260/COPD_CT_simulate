"""Model Context Protocol (MCP) front-end for the face-atlas engine.

Every viewer operation is exposed as an MCP tool (JSON-RPC 2.0) and every
"what did the user do" record — cut / erase / crop / shell strip / pipeline —
is exposed both as a tool result and as a readable resource, so an agent can
follow the session in real time and build on it.

Transport: ``POST /mcp?t=<token>`` on the engine's own HTTP port (JSON in,
JSON out).  ``mcp_stdio.py`` bridges stdio clients to the same endpoint.
"""

from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Optional, Tuple

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "face-atlas"
SERVER_VERSION = "1.1.4"

# name, op, description, schema-properties, required
TOOL_DEFS: List[Tuple[str, Optional[str], str, Dict[str, Any], List[str]]] = [
    ("fa_state", None,
     "读取查看器完整状态：样本、窗宽窗位、十字线、VR 相机、裁剪框、编辑操作、技能剥离、流水线、处理记录、MCP 调用统计。",
     {}, []),
    ("fa_samples", None,
     "列出数据根目录下识别到的样本（DICOM 序列）与 VG 工程（.vag / .vgl+.raw）。",
     {}, []),
    ("fa_open_case", "open_case",
     "加载样本；VG 工程会自动调用技能脚本转 DICOM 后加载。",
     {"id": {"type": "string", "description": "样本 id（来自 fa_samples）"}}, ["id"]),
    ("fa_thumbnail", "thumbnail",
     "返回样本缩略图文件路径（缓存里没有就现生成）。",
     {"id": {"type": "string", "description": "样本 id（来自 fa_samples）"}}, ["id"]),
    ("fa_close_case", "close_case",
     "关闭当前样本，释放体积内存（相机与编辑状态随之清空）。", {}, []),
    ("fa_scan", "set_root",
     "切换数据根目录并重新识别（含 .vag/.vgl 工程）。",
     {"root": {"type": "string", "description": "新的数据根目录"}}, ["root"]),
    ("fa_set_window", "set_window",
     "设置 MPR 窗宽窗位（HU）。",
     {"center": {"type": "number"}, "width": {"type": "number"}}, ["center", "width"]),
    ("fa_window_preset", "window_preset",
     "套用窗宽窗位预设（名称见 fa_state.presets.window，另支持 auto）。",
     {"name": {"type": "string"}}, ["name"]),
    ("fa_page", "page",
     "MPR 翻页；axis=axial|coronal|sagittal，delta 为层数增量。",
     {"axis": {"type": "string", "enum": ["axial", "coronal", "sagittal"]},
      "delta": {"type": "integer"}}, ["axis", "delta"]),
    ("fa_mpr_zoom", "mpr_zoom",
     "缩放单个 MPR 面板：给 zoom 用绝对值，给 factor 则按倍率叠加（结果钳在 0.4–10）。",
     {"axis": {"type": "string", "enum": ["axial", "coronal", "sagittal"]},
      "factor": {"type": "number"}, "zoom": {"type": "number"}}, ["axis"]),
    ("fa_mpr_pan", "mpr_pan",
     "平移单个 MPR 面板（像素增量）。",
     {"axis": {"type": "string", "enum": ["axial", "coronal", "sagittal"]},
      "dx": {"type": "number"}, "dy": {"type": "number"}}, ["axis"]),
    ("fa_mpr_reset", "mpr_reset",
     "重置 MPR 缩放与平移（省略 axis 则三格全部重置）。",
     {"axis": {"type": "string", "enum": ["axial", "coronal", "sagittal"]}}, []),
    ("fa_set_crosshair", "set_crosshair",
     "移动十字线（像素坐标，可只给其中一两个轴）；VR 视图里的三条正交指示线同步跟随。",
     {"x": {"type": "integer"}, "y": {"type": "integer"}, "z": {"type": "integer"}}, []),
    ("fa_crosshair_visible", "crosshair_visible",
     "显示 / 隐藏十字线（MPR 两条线 + VR 三条正交指示线）。",
     {"visible": {"type": "boolean"}}, ["visible"]),
    ("fa_vr_preset", "vr_preset",
     "切换 VR 传递函数预设。",
     {"name": {"type": "string", "description": "如 tissue / bone / reveal / internal"}}, ["name"]),
    ("fa_vr_orbit", "vr_orbit",
     "旋转 VR 相机（角度增量）。",
     {"azimuth": {"type": "number"}, "elevation": {"type": "number"}}, []),
    ("fa_vr_zoom", "vr_zoom", "VR 缩放（factor>1 拉近）。",
     {"factor": {"type": "number"}}, ["factor"]),
    ("fa_vr_reset", "vr_reset", "重置 VR 相机。", {}, []),
    ("fa_vr_pan", "vr_pan",
     "平移 VR 视图（屏幕像素增量：dx 向右、dy 向上）；只移动相机与视点，不改体积数据。",
     {"dx": {"type": "number", "description": "水平像素增量，右为正"},
      "dy": {"type": "number", "description": "垂直像素增量，上为正"}}, ["dx", "dy"]),
    ("fa_vr_camera", "vr_camera",
     "绝对设置 VR 相机（世界坐标 mm）：可只给其中几项；给 distance 则沿当前视线拉近/推远。"
     "配合 fa_state.vr.camera 可精确保存并还原视角。",
     {"position": {"type": "array", "items": {"type": "number"}, "description": "[x,y,z] 相机位置"},
      "focal": {"type": "array", "items": {"type": "number"}, "description": "[x,y,z] 视点"},
      "view_up": {"type": "array", "items": {"type": "number"}, "description": "[x,y,z] 上方向"},
      "distance": {"type": "number", "description": "与视点的距离，仅当未给 position 时生效"}}, []),
    ("fa_vr_tf", "vr_tf",
     "微调 VR 传递函数：offset 沿 HU 平移、gain 缩放不透明度；reset=true 还原。",
     {"offset": {"type": "number"}, "gain": {"type": "number"}, "reset": {"type": "boolean"}}, []),
    ("fa_view_save", "view_save",
     "把当前 VR 相机存成命名视角（同名覆盖），返回 view id；之后 fa_view_restore 可精确还原。"
     "视角跟着工作区落盘（views.json），引擎重启后仍在。",
     {"name": {"type": "string", "description": "视角名，如 hero / left-oblique"},
      "note": {"type": "string", "description": "备注（可选）"}}, []),
    ("fa_view_restore", "view_restore",
     "还原已保存的 VR 视角（给 id 或 name）；返回还原后的实际相机。",
     {"id": {"type": "string"}, "name": {"type": "string"}}, []),
    ("fa_view_list", "view_list",
     "列出已保存的视角：id / name / note / 样本 / 保存时间 / 相机位姿。", {}, []),
    ("fa_view_delete", "view_delete",
     "删除一个已保存的视角（给 id 或 name）。",
     {"id": {"type": "string"}, "name": {"type": "string"}}, []),
    ("fa_vr_tool", "vr_tool",
     "切换 VR 工具：none / cut / erase / tf / crop。",
     {"tool": {"type": "string", "enum": ["none", "cut", "erase", "tf", "crop"]}}, ["tool"]),
    ("fa_vr_cut", "vr_cut",
     "切割体渲染：默认按屏幕多边形（points，删轮廓内/外）；也可以给 box=[x0,y0,z0,x1,y1,z1]（mm）直接删一个世界坐标盒。"
     "返回 started=true 后异步执行，用 fa_ops 或 fa_state.vr.edits 读被删体素数与包围盒。",
     {"points": {"type": "array", "items": {"type": "array", "items": {"type": "number"}},
                 "description": "[[x,y], ...] 至少 3 点（屏幕帧像素）"},
      "box": {"type": "array", "items": {"type": "number"},
              "description": "[x0,y0,z0,x1,y1,z1] 世界坐标 mm"},
      "mode": {"type": "string", "enum": ["inside", "outside"]},
      "ref_w": {"type": "integer"}, "ref_h": {"type": "integer"}}, []),
    ("fa_vr_erase", "vr_erase",
     "笔刷擦除：points + radius（屏幕像素）；也可给 box（mm）或 sphere=[cx,cy,cz,r]（mm）按几何体擦除。"
     "结果同样从 fa_ops / fa_state.vr.edits 读。",
     {"points": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}},
      "box": {"type": "array", "items": {"type": "number"},
              "description": "[x0,y0,z0,x1,y1,z1] 世界坐标 mm"},
      "sphere": {"type": "array", "items": {"type": "number"},
                 "description": "[cx,cy,cz,r] 世界坐标 mm"},
      "radius": {"type": "number"},
      "ref_w": {"type": "integer"}, "ref_h": {"type": "integer"}}, []),
    ("fa_vr_undo", "vr_undo", "撤销上一步 VR 编辑。", {}, []),
    ("fa_vr_clear_edits", "vr_clear_edits", "清空全部 VR 编辑（切割/擦除）。", {}, []),
    ("fa_segmentation_set", "segmentation_set",
     "挂一个分割掩膜（.npy，3D，按 VR 工作格最近邻重采样）：clip 模式下掩膜外全部透明，"
     "invert=true 反过来只留掩膜内。用于 TotalSegmentator 结果在 VR 里只显示指定结构。",
     {"mask_path": {"type": "string", "description": ".npy 路径（3D，任意形状，自动重采样）"},
      "mask_b64": {"type": "string", "description": "或直接给 .npy 的 base64"},
      "label": {"type": "string", "description": "结构名，如 liver"},
      "invert": {"type": "boolean", "description": "true=只保留掩膜内"}}, []),
    ("fa_segmentation_clear", "segmentation_clear", "清除分割掩膜（恢复完整体渲染）。", {}, []),
    ("fa_segmentation_state", "segmentation_state",
     "读取当前分割掩膜状态（applied/path/label/voxels/grid_shape/rule）。", {}, []),
    ("fa_ops", None,
     "列出当前 VR 编辑明细：每条含空间（screen/world）、多边形或盒/球参数、"
     "**被删体素数 voxels** 与**包围盒 bbox_voxel / bbox_mm**，用于审计与复现。",
     {}, []),
    ("fa_crop", "vr_crop",
     "设置或重置六面体裁剪框；box=[x0,y0,z0,x1,y1,z1]，unit=mm（默认）或 voxel（显示体索引，"
     "与 MPR / 十字线同一套坐标）。返回结果含 box / box_voxel / box_display_voxel / extent_mm。",
     {"box": {"type": "array", "items": {"type": "number"}},
      "unit": {"type": "string", "enum": ["mm", "voxel"]}}, []),
    ("fa_crop_state", "vr_crop_handles",
     "读取裁剪框状态（enabled / box mm / box_voxel / box_display_voxel / size_mm / extent_mm）"
     "与六个面中心手柄的屏幕坐标。",
     {"ref_w": {"type": "integer"}, "ref_h": {"type": "integer"}}, []),
    ("fa_crop_drag", "vr_crop_drag",
     "把某个裁剪面拖到屏幕坐标（axis=x|y|z，side=min|max）。",
     {"x": {"type": "number"}, "y": {"type": "number"},
      "axis": {"type": "string", "enum": ["x", "y", "z"]},
      "side": {"type": "string", "enum": ["min", "max"]},
      "ref_w": {"type": "integer"}, "ref_h": {"type": "integer"}}, ["x", "y", "axis", "side"]),
    ("fa_crop_hit", "vr_crop_hit",
     "拾取屏幕坐标 (x,y) 下最近的裁剪面手柄（ref 尺寸省略时用当前 VR 帧）。",
     {"x": {"type": "number"}, "y": {"type": "number"}}, ["x", "y"]),
    ("fa_crop_hover", "vr_crop_hover",
     "高亮某个裁剪手柄（省略 x/y 则清除高亮）。",
     {"x": {"type": "number"}, "y": {"type": "number"}}, []),
    ("fa_skill_strip", "skill_strip",
     "face-atlas Stage 1a 面壳剥离（depth_mm 默认 0.5；reset=true 还原）。",
     {"depth_mm": {"type": "number"}, "reset": {"type": "boolean"}}, []),
    ("fa_skill_pipeline_start", "skill_pipeline_start",
     "后台启动分工况流水线（Stage0 密度分层 + Stage1 壳剔除/纹理细分 + 报告）。",
     {"profile": {"type": "string", "enum": ["face", "neutral"]},
      "max_voxels": {"type": "integer"}}, []),
    ("fa_skill_pipeline_stop", "skill_pipeline_stop", "停止流水线。", {}, []),
    ("fa_skill_pipeline_state", "skill_pipeline_state",
     "流水线状态、日志尾部与产物列表。", {}, []),
    ("fa_history", None,
     "处理记录：每条含数据名称、处理方法、时间、状态、用时、产物；覆盖 面壳剥离 / 分工况流水线 / VG 转换。",
     {"limit": {"type": "integer"}}, []),
    ("fa_history_get", "skill_history_get",
     "按 id 读取一条处理记录详情（id 来自 fa_history）。",
     {"id": {"type": "string"}}, ["id"]),
    ("fa_log", None, "引擎操作日志尾部（含 MCP 调用记录）。",
     {"limit": {"type": "integer"}}, []),
    ("fa_screenshot", None,
     "截取四个视图为 JPEG，返回文件路径（供智能体查看当前画面）。",
     {"width": {"type": "integer"}, "height": {"type": "integer"}}, []),
]

RESOURCES = [
    ("faceatlas://state", "查看器状态", "application/json"),
    ("faceatlas://ops", "VR 编辑操作明细", "application/json"),
    ("faceatlas://history", "处理记录", "application/json"),
    ("faceatlas://log", "引擎日志", "text/plain"),
    ("faceatlas://mcp-log", "MCP 调用日志", "application/json"),
]


def tool_definitions() -> List[Dict]:
    out = []
    for name, op, desc, props, required in TOOL_DEFS:
        out.append({
            "name": name,
            "description": desc,
            "inputSchema": {"type": "object", "properties": props, "required": required},
        })
    return out


class MCPBridge:
    """Glue between MCP JSON-RPC and the session."""

    def __init__(self, session) -> None:
        self.session = session
        self.by_name = {d[0]: d for d in TOOL_DEFS}
        self.calls = 0

    # ------------------------------------------------------------------ logging
    def _record(self, tool: str, args: Dict, ok: bool, ms: float, summary: str) -> None:
        self.calls += 1
        self.session.record_mcp({
            "t": time.time(),
            "time": time.strftime("%H:%M:%S"),
            "tool": tool,
            "args": _short_args(args),
            "ok": ok,
            "ms": round(ms, 1),
            "summary": summary,
        })

    # ------------------------------------------------------------------- tools
    def call_tool(self, name: str, args: Optional[Dict] = None) -> Dict:
        spec = self.by_name.get(name)
        if spec is None:
            return {"isError": True, "content": [{"type": "text", "text": f"unknown tool {name!r}"}]}
        args = dict(args or {})
        t0 = time.time()
        ok = True
        try:
            result = self._dispatch(name, spec[1], args)
        except Exception as exc:                            # noqa: BLE001
            ok = False
            result = {"error": f"{type(exc).__name__}: {exc}"}
        ms = (time.time() - t0) * 1000.0
        summary = _summarise(name, result, ok)
        self._record(name, args, ok, ms, summary)
        return {
            "isError": not ok,
            "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)[:120000]}],
        }

    def _dispatch(self, name: str, op: Optional[str], args: Dict):
        s = self.session
        if name == "fa_state":
            state = s.state()
            state.get("mcp", {}).pop("log", None)     # keep the payload readable
            state["history"] = state.get("history", [])[:10]
            state["log"] = state.get("log", [])[-20:]
            return state
        if name == "fa_samples":
            with s.lock:
                return {"root": s.root, "cases": [c.as_dict() for c in s.cases]}
        if name == "fa_ops":
            with s.lock:
                ops = [o.as_dict() for o in s.ops.ops]
                crop = s._crop_with_units()
                edits = s._edit_stats()
            return {"count": len(ops), "ops": ops, "edits": edits,
                    "crop": crop, "shell": s._skill_state() if hasattr(s, "_skill_state") else {}}
        if name == "fa_history":
            return {"history": s.history.list(int(args.get("limit") or 60))}
        if name == "fa_log":
            with s.lock:
                return {"log": list(s.log[-int(args.get("limit") or 120):])}
        if name == "fa_screenshot":
            return self._screenshot(int(args.get("width") or 900), int(args.get("height") or 700))

        # ops that need the current VR frame size
        if op in ("vr_cut", "vr_erase", "vr_crop_drag", "vr_crop_handles",
                  "vr_crop_hit", "vr_crop_hover") \
                and "ref_w" not in args and "ref_h" not in args:
            with s.lock:
                args["ref_w"], args["ref_h"] = int(s.vr_frame[0]), int(s.vr_frame[1])
        return s.call(op, {k: v for k, v in args.items() if v is not None})

    def _screenshot(self, width: int, height: int) -> Dict:
        import os
        import time as _time
        out_dir = os.path.join(self.session.logs_dir, "mcp_shots")
        os.makedirs(out_dir, exist_ok=True)
        stamp = _time.strftime("%Y%m%d-%H%M%S")
        files = {}
        for pane in ("vr", "axial", "coronal", "sagittal"):
            try:
                data, _ctype = self.session.frame(pane, width, height)
            except Exception:                               # noqa: BLE001
                continue
            path = os.path.join(out_dir, f"{stamp}-{pane}.jpg")
            with open(path, "wb") as fh:
                fh.write(data)
            files[pane] = path
        return {"files": files, "width": width, "height": height}

    # --------------------------------------------------------------- resources
    def read_resource(self, uri: str) -> Dict:
        s = self.session
        if uri == "faceatlas://state":
            text = json.dumps(s.state(), ensure_ascii=False)
        elif uri == "faceatlas://ops":
            with s.lock:
                text = json.dumps({"ops": [o.as_dict() for o in s.ops.ops]}, ensure_ascii=False)
        elif uri == "faceatlas://history":
            text = json.dumps({"history": s.history.list(120)}, ensure_ascii=False)
        elif uri == "faceatlas://log":
            with s.lock:
                text = "\n".join(s.log[-200:])
        elif uri == "faceatlas://mcp-log":
            text = json.dumps({"log": s.mcp_log_snapshot(120)}, ensure_ascii=False)
        else:
            raise KeyError(uri)
        return {"contents": [{"uri": uri, "mimeType": "application/json", "text": text}]}

    # -------------------------------------------------------------- json-rpc
    def handle(self, payload: Dict) -> Optional[Dict]:
        if not isinstance(payload, dict):
            return {"jsonrpc": "2.0", "id": None,
                    "error": {"code": -32600, "message": "invalid request"}}
        rid = payload.get("id")
        method = payload.get("method") or ""
        params = payload.get("params") or {}

        if method == "initialize":
            result = {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False},
                                 "resources": {"subscribe": False, "listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": ("face-atlas 查看器：可用工具读取/操作样本、窗宽窗位、MPR、VR 相机与工具、"
                                 "切割/擦除/裁剪框、技能面壳剥离与流水线，并读取 处理记录/MCP 调用日志。"),
            }
        elif method == "tools/list":
            result = {"tools": tool_definitions()}
        elif method == "tools/call":
            result = self.call_tool(params.get("name", ""), params.get("arguments") or {})
        elif method == "resources/list":
            result = {"resources": [{"uri": u, "name": n, "mimeType": m} for u, n, m in RESOURCES]}
        elif method in ("resources/templates/list", "prompts/list"):
            result = {} if method.endswith("templates/list") else {"prompts": []}
        elif method == "resources/read":
            result = self.read_resource(params.get("uri", ""))
        elif method in ("ping", "notifications/initialized", "notifications/cancelled"):
            result = {}
        else:
            return {"jsonrpc": "2.0", "id": rid,
                    "error": {"code": -32601, "message": f"method not found: {method}"}}
        return {"jsonrpc": "2.0", "id": rid, "result": result}


def _short_args(args: Dict) -> str:
    parts = []
    for key, value in list(args.items())[:4]:
        text = json.dumps(value, ensure_ascii=False)
        if len(text) > 40:
            text = text[:37] + "…"
        parts.append(f"{key}={text}")
    return " ".join(parts)


def _summarise(name: str, result: Any, ok: bool) -> str:
    if not ok:
        return str(result.get("error", "error"))[:120]
    if not isinstance(result, dict):
        return str(result)[:100]
    for key in ("count", "started", "ok", "cases", "files", "history", "log"):
        if key in result:
            value = result[key]
            if isinstance(value, list):
                return f"{key}: {len(value)}"
            return f"{key}: {value}"
    if "crop" in result:
        crop = result["crop"] or {}
        return f"crop box={crop.get('box')}"
    if "wl" in result:
        return f"wl={result['wl']}"
    if "tool" in result:
        return f"tool={result['tool']}"
    return "ok"
