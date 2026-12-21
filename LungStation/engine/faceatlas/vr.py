"""Off-screen VTK volume renderer for microCT face specimens.

The renderer owns a VTK pipeline (GPU ray casting) and returns JPEG frames.
Cut / erase / crop never touch the source volume: the volume renderer works on
a scratch copy of the working grid where deleted voxels carry a sentinel HU
value that every transfer function maps to fully transparent.
"""

from __future__ import annotations

import io
import math
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import vtk
from PIL import Image
from vtk.util import numpy_support

from .presets import DEFAULT_PRESET, PRESETS, get_preset
from .volume import fit_size
from .volume import Volume

DELETED_HU = -3000
TF_OFFSET_RANGE = (-1800.0, 3000.0)     # keeps the sentinel point below every node
TF_GAIN_RANGE = (0.02, 2.5)


class VRView:
    def __init__(self) -> None:
        self.volume: Optional[Volume] = None
        self.base: Optional[np.ndarray] = None       # (nz, ny, nx) int16
        self.cur: Optional[np.ndarray] = None
        self.last_size: Tuple[int, int] = (900, 700)
        self.preset = "overview"
        self.preset_label = "全组织"
        self.tf_offset = 0.0
        self.tf_gain = 1.0
        self.crop = {"enabled": False, "rect": None}

        self.img = vtk.vtkImageData()
        self.mapper = vtk.vtkGPUVolumeRayCastMapper()
        self.mapper.SetInputData(self.img)
        self.mapper.SetBlendModeToComposite()
        self.mapper.SetUseJittering(0)
        self.mapper.SetCropping(0)

        self.color_tf = vtk.vtkColorTransferFunction()
        self.opacity_tf = vtk.vtkPiecewiseFunction()
        self.gradient_tf = vtk.vtkPiecewiseFunction()

        self.prop = vtk.vtkVolumeProperty()
        self.prop.SetColor(self.color_tf)
        self.prop.SetScalarOpacity(self.opacity_tf)
        self.prop.SetInterpolationTypeToLinear()
        self.prop.ShadeOn()
        self.prop.SetAmbient(0.26)
        self.prop.SetDiffuse(0.74)
        self.prop.SetSpecular(0.22)
        self.prop.SetSpecularPower(18.0)

        self.actor = vtk.vtkVolume()
        self.actor.SetMapper(self.mapper)
        self.actor.SetProperty(self.prop)

        # crop box: translucent faces + wireframe edges + one highlight quad
        self.crop_box = None
        self.crop_hover = None
        self.box_visible = False

        self.box_src = vtk.vtkCubeSource()
        self.box_faces_mapper = vtk.vtkPolyDataMapper()
        self.box_faces_mapper.SetInputConnection(self.box_src.GetOutputPort())
        self.box_faces_actor = vtk.vtkActor()
        self.box_faces_actor.SetMapper(self.box_faces_mapper)
        face_prop = self.box_faces_actor.GetProperty()
        face_prop.SetColor(0.32, 0.78, 1.0)
        face_prop.SetOpacity(0.075)
        face_prop.LightingOff()
        face_prop.SetBackfaceCulling(0)

        self.box_edge_points = vtk.vtkPoints()
        self.box_edge_lines = vtk.vtkCellArray()
        self.box_edges_pd = vtk.vtkPolyData()
        self.box_edges_pd.SetPoints(self.box_edge_points)
        self.box_edges_pd.SetLines(self.box_edge_lines)
        self.box_edges_mapper = vtk.vtkPolyDataMapper()
        self.box_edges_mapper.SetInputData(self.box_edges_pd)
        self.box_edges_actor = vtk.vtkActor()
        self.box_edges_actor.SetMapper(self.box_edges_mapper)
        self.box_edges_actor.GetProperty().SetColor(0.50, 0.90, 1.0)
        self.box_edges_actor.GetProperty().SetLineWidth(1.6)

        self.hl_plane = vtk.vtkPlaneSource()
        self.hl_mapper = vtk.vtkPolyDataMapper()
        self.hl_mapper.SetInputConnection(self.hl_plane.GetOutputPort())
        self.hl_actor = vtk.vtkActor()
        self.hl_actor.SetMapper(self.hl_mapper)
        self.hl_actor.GetProperty().SetColor(0.62, 0.95, 1.0)
        self.hl_actor.GetProperty().SetOpacity(0.26)
        self.hl_actor.GetProperty().LightingOff()
        self.hl_actor.SetVisibility(0)

        # 十字线指示线：三条沿 X/Y/Z 的正交线，交于 MPR 十字线的体素位置
        # （与 MPR 里画的那两条琥珀色线同色：RGB 255,170,40）
        self.slice_actors: List = []
        self.slice_lines: List = []
        self.slice_cross: Optional[Tuple[int, int, int]] = None
        self.slice_visible = True
        cross_color = (1.0, 0.667, 0.157)
        for _axis in (0, 1, 2):
            line = vtk.vtkLineSource()
            line.SetPoint1(0.0, 0.0, 0.0)
            line.SetPoint2(0.0, 0.0, 0.0)
            line_mapper = vtk.vtkPolyDataMapper()
            line_mapper.SetInputConnection(line.GetOutputPort())
            line_actor = vtk.vtkActor()
            line_actor.SetMapper(line_mapper)
            line_actor.GetProperty().SetColor(*cross_color)
            line_actor.GetProperty().SetLineWidth(2.0)
            line_actor.GetProperty().LightingOff()
            line_actor.SetVisibility(0)
            line_actor.PickableOff()
            self.slice_lines.append(line)
            self.slice_actors.append(line_actor)
        # 交点小球（对应 MPR 十字线中心的圆圈）
        self.cross_marker = vtk.vtkSphereSource()
        self.cross_marker.SetThetaResolution(16)
        self.cross_marker.SetPhiResolution(10)
        self.cross_marker.SetRadius(2.0)
        marker_mapper = vtk.vtkPolyDataMapper()
        marker_mapper.SetInputConnection(self.cross_marker.GetOutputPort())
        self.cross_marker_actor = vtk.vtkActor()
        self.cross_marker_actor.SetMapper(marker_mapper)
        self.cross_marker_actor.GetProperty().SetColor(*cross_color)
        self.cross_marker_actor.GetProperty().LightingOff()
        self.cross_marker_actor.SetVisibility(0)
        self.cross_marker_actor.PickableOff()

        # six draggable sphere handles, one at the centre of each crop face
        self.handle_sources = []
        self.handle_actors = []
        self.handle_radius = 1.0
        for _ in range(6):
            sphere = vtk.vtkSphereSource()
            sphere.SetThetaResolution(20)
            sphere.SetPhiResolution(12)
            sphere_mapper = vtk.vtkPolyDataMapper()
            sphere_mapper.SetInputConnection(sphere.GetOutputPort())
            sphere_actor = vtk.vtkActor()
            sphere_actor.SetMapper(sphere_mapper)
            sphere_actor.GetProperty().SetColor(0.45, 0.92, 1.0)
            sphere_actor.GetProperty().LightingOff()
            sphere_actor.SetVisibility(0)
            self.handle_sources.append(sphere)
            self.handle_actors.append(sphere_actor)

        for actor in (self.box_faces_actor, self.box_edges_actor, self.hl_actor,
                      *self.handle_actors):
            actor.SetVisibility(0)

        self.renderer = vtk.vtkRenderer()
        self.renderer.SetBackground(0.031, 0.043, 0.063)
        self.renderer.SetBackground2(0.075, 0.098, 0.137)
        self.renderer.GradientBackgroundOn()
        self.renderer.AddVolume(self.actor)
        self.renderer.AddActor(self.box_faces_actor)
        self.renderer.AddActor(self.box_edges_actor)
        self.renderer.AddActor(self.hl_actor)
        for actor in self.handle_actors:
            self.renderer.AddActor(actor)

        self.renderer.GetActiveCamera().SetParallelProjection(0)

        self.rw = vtk.vtkRenderWindow()
        self.rw.SetOffScreenRendering(1)
        self.rw.SetMultiSamples(0)
        self.rw.AddRenderer(self.renderer)

        # 十字线单独一层：保留颜色缓冲、清深度 → 永远画在体渲染之上，不会被组织挡住
        self.cross_renderer = vtk.vtkRenderer()
        self.cross_renderer.SetLayer(1)
        self.cross_renderer.SetPreserveColorBuffer(1)
        self.cross_renderer.SetPreserveDepthBuffer(0)
        self.cross_renderer.SetActiveCamera(self.renderer.GetActiveCamera())
        for cross_actor in self.slice_actors:
            self.cross_renderer.AddActor(cross_actor)
        self.cross_renderer.AddActor(self.cross_marker_actor)
        self.rw.SetNumberOfLayers(2)
        self.rw.AddRenderer(self.cross_renderer)
        self.rw.SetSize(*self.last_size)

        self.w2i = vtk.vtkWindowToImageFilter()
        self.w2i.SetInput(self.rw)
        self.w2i.SetReadFrontBuffer(False)
        self.w2i.SetInputBufferTypeToRGB()
        self.w2i.ReadFrontBufferOff()

        self.set_preset(self.preset)

    # ------------------------------------------------------------------ volume
    def set_volume(self, vol: Volume) -> None:
        self.volume = vol
        self.slice_cross = None
        for slice_actor in self.slice_actors:
            slice_actor.SetVisibility(0)
        self.cross_marker_actor.SetVisibility(0)
        nz, ny, nx = vol.shape_zyx
        sx, sy, sz = vol.spacing
        self.img.SetDimensions(nx, ny, nz)
        self.img.SetSpacing(sx, sy, sz)
        self.img.SetOrigin(0.0, 0.0, 0.0)
        self.base = np.ascontiguousarray(vol.data)
        self.cur = self.base.copy()
        self.content_bounds = self._content_bounds(sx, sy, sz)
        self._refresh_scalars()
        self.volume_diag = float(np.linalg.norm(np.array(vol.size_mm(), dtype=float)))
        self.prop.SetScalarOpacityUnitDistance(max(1e-4, float(np.mean(vol.spacing))))
        self.mapper.SetSampleDistance(0.0)
        self.crop_box = None
        self.reset_crop_box()
        self.set_box_visible(False)
        self.reset_camera()

    def _content_bounds(self, sx: float, sy: float, sz: float) -> Tuple[float, float, float, float, float, float]:
        """Bounding box of non-air voxels so the initial camera frames the specimen."""
        assert self.base is not None
        body = self.base > -400
        z_any = body.any(axis=(1, 2))
        y_any = body.any(axis=(0, 2))
        x_any = body.any(axis=(0, 1))
        if not (z_any.any() and y_any.any() and x_any.any()):
            nz, ny, nx = self.base.shape
            return (0.0, nx * sx, 0.0, ny * sy, 0.0, nz * sz)
        z0 = int(np.argmax(z_any))
        z1 = int(len(z_any) - np.argmax(z_any[::-1]) - 1)
        y0 = int(np.argmax(y_any))
        y1 = int(len(y_any) - np.argmax(y_any[::-1]) - 1)
        x0 = int(np.argmax(x_any))
        x1 = int(len(x_any) - np.argmax(x_any[::-1]) - 1)
        return (x0 * sx, (x1 + 1) * sx, y0 * sy, (y1 + 1) * sy, z0 * sz, (z1 + 1) * sz)

    def _refresh_scalars(self) -> None:
        assert self.cur is not None
        flat = np.ascontiguousarray(self.cur.ravel())
        arr = numpy_support.numpy_to_vtk(flat, deep=0, array_type=vtk.VTK_SHORT)
        arr.SetName("HU")
        self._scalar_ref = flat                      # keep alive (deep=0)
        self.img.GetPointData().SetScalars(arr)
        self.img.Modified()
        # 切割/擦除后十字线位置不变，重新贴一次（slice_cross 以 mm 记）
        if self.slice_cross is not None and self.volume is not None:
            xm, ym, zm = self.slice_cross
            self.set_crosshair(xm, ym, zm, visible=self.slice_visible)

    # ------------------------------------------------------------------ preset
    def set_preset(self, name: str) -> None:
        key = name if name in PRESETS else DEFAULT_PRESET
        preset = PRESETS[key]
        self.preset = key
        self.preset_label = preset.label
        self.tf_offset = 0.0
        self.tf_gain = 1.0
        self._apply_lighting(preset)
        self._apply_tf(preset.colors, preset.opacity)

    def _apply_lighting(self, preset) -> None:
        """Per-preset lighting — the Slicer/VTK presets each carry their own."""
        self.prop.SetAmbient(float(preset.ambient))
        self.prop.SetDiffuse(float(preset.diffuse))
        self.prop.SetSpecular(float(preset.specular))
        self.prop.SetSpecularPower(float(preset.specular_power))
        if preset.shade:
            self.prop.ShadeOn()
        else:
            self.prop.ShadeOff()
        self.prop.Modified()

    def set_tf(self, offset: Optional[float] = None,
               gain: Optional[float] = None) -> Dict[str, float]:
        """Shift / scale the active transfer function (interactive TF dragging).

        ``offset`` slides every node along HU (left/right drag) and ``gain``
        multiplies the opacity curve (up/down drag).
        """
        if offset is not None:
            self.tf_offset = float(np.clip(float(offset), TF_OFFSET_RANGE[0], TF_OFFSET_RANGE[1]))
        if gain is not None:
            self.tf_gain = float(np.clip(float(gain), TF_GAIN_RANGE[0], TF_GAIN_RANGE[1]))
        preset = get_preset(self.preset)
        self._apply_tf(preset.colors, preset.opacity)
        return {"offset": round(self.tf_offset, 2), "gain": round(self.tf_gain, 4)}

    def _apply_tf(self, colors, opacity) -> None:
        off = self.tf_offset
        gain = self.tf_gain
        self.color_tf.RemoveAllPoints()
        for hu, r, g, b in colors:
            self.color_tf.AddRGBPoint(float(hu) + off, float(r), float(g), float(b))
        self.color_tf.AddRGBPoint(DELETED_HU, 0.0, 0.0, 0.0)
        self.opacity_tf.RemoveAllPoints()
        for hu, a in opacity:
            self.opacity_tf.AddPoint(float(hu) + off, float(min(1.0, max(0.0, a * gain))))
        self.opacity_tf.AddPoint(DELETED_HU, 0.0)
        self.prop.Modified()

    def apply_deleted(self, mask: Optional[np.ndarray]) -> None:
        """Paint ``mask`` as deleted voxels (sentinel HU, zero opacity)."""
        if self.base is None or self.cur is None:
            return
        if mask is None:
            if not np.array_equal(self.cur, self.base):
                np.copyto(self.cur, self.base)
                self._refresh_scalars()
            return
        np.copyto(self.cur, self.base)
        np.copyto(self.cur, np.int16(DELETED_HU), where=mask)
        self._refresh_scalars()

    # -------------------------------------------------------------------- crop
    # The crop region is an axis aligned hexahedral box in volume (world)
    # space.  All six faces are draggable: a click picks the nearest face under
    # the cursor (Shift picks the opposite one) and dragging slides that plane
    # along its own axis, using the closest point between the mouse ray and the
    # axis line.  Cropping uses the mapper's region cropping, so the volume
    # data is never modified.

    def reset_crop_box(self) -> Dict:
        if self.volume is None:
            return {"enabled": False, "box": None, "size_mm": None, "origin_mm": None}
        nz, ny, nx = self.volume.shape_zyx
        sx, sy, sz = self.volume.spacing
        self.crop_box = [0.0, 0.0, 0.0, (nx - 1) * sx, (ny - 1) * sy, (nz - 1) * sz]
        self.crop_hover = None
        self._apply_crop_box()
        self._update_box_actors()
        return self.crop_state()

    def crop_state(self) -> Dict:
        if self.volume is None or self.crop_box is None:
            return {"enabled": False, "box": None, "size_mm": None, "origin_mm": None}
        box = [float(v) for v in self.crop_box]
        lo, hi = self._volume_extent()
        eps = 1e-3
        enabled = (box[0] > lo[0] + eps or box[1] > lo[1] + eps or box[2] > lo[2] + eps
                   or box[3] < hi[0] - eps or box[4] < hi[1] - eps or box[5] < hi[2] - eps)
        return {
            "enabled": bool(enabled),
            "box": [round(v, 3) for v in box],
            "size_mm": [round(box[3] - box[0], 2), round(box[4] - box[1], 2),
                        round(box[5] - box[2], 2)],
            "origin_mm": [round(box[0], 2), round(box[1], 2), round(box[2], 2)],
            "hover": self.crop_hover,
            "visible": bool(getattr(self, "box_visible", False)),
        }

    def set_crop_box(self, box: Sequence[float]) -> Dict:
        if self.volume is None or box is None or len(box) != 6:
            return self.crop_state()
        self.crop_box = self._clamp_box([float(v) for v in box])
        self._apply_crop_box()
        self._update_box_actors()
        return self.crop_state()

    def set_box_visible(self, visible: bool, faces: Optional[bool] = None) -> None:
        self.box_visible = bool(visible)
        self.box_faces_on = bool(visible) if faces is None else bool(faces)
        self._update_box_visibility()

    # ------------------------------------------------------------------ picking
    def _handle_centers(self):
        """Six (axis, side, world centre) handle positions, one per face."""
        if self.crop_box is None:
            return []
        b = self.crop_box
        cx = (b[0] + b[3]) * 0.5
        cy = (b[1] + b[4]) * 0.5
        cz = (b[2] + b[5]) * 0.5
        return [
            ("x", "min", (b[0], cy, cz)),
            ("x", "max", (b[3], cy, cz)),
            ("y", "min", (cx, b[1], cz)),
            ("y", "max", (cx, b[4], cz)),
            ("z", "min", (cx, cy, b[2])),
            ("z", "max", (cx, cy, b[5])),
        ]

    def _handle_pixel_radius(self, w: int, h: int) -> float:
        """Approximate on-screen radius (frame pixels) of one sphere handle."""
        handles = self._handle_centers()
        if not handles:
            return 14.0
        cam = self.renderer.GetActiveCamera()
        view = cam.GetViewTransformMatrix()
        rot = np.array([[view.GetElement(i, j) for j in range(3)] for i in range(3)])
        right = rot.T @ np.array([1.0, 0.0, 0.0])
        matrix = self.composite_matrix(w, h)

        def project(point):
            clip = matrix @ np.array([point[0], point[1], point[2], 1.0], dtype=float)
            if clip[3] <= 1e-9:
                return None
            return ((clip[0] / clip[3] * 0.5 + 0.5) * w,
                    (1.0 - (clip[1] / clip[3] * 0.5 + 0.5)) * h)

        center = handles[0][2]
        edge = (center[0] + right[0] * self.handle_radius,
                center[1] + right[1] * self.handle_radius,
                center[2] + right[2] * self.handle_radius)
        a = project(center)
        b = project(edge)
        if a is None or b is None:
            return 14.0
        return float(math.hypot(a[0] - b[0], a[1] - b[1]))

    def crop_handles(self, w: int, h: int) -> List[Dict]:
        """Screen positions (frame pixels) of the six sphere handles."""
        if self.volume is None or self.crop_box is None:
            return []
        w = max(1, int(w))
        h = max(1, int(h))
        matrix = self.composite_matrix(w, h)
        radius_px = round(self._handle_pixel_radius(w, h), 1)
        out = []
        for axis, side, center in self._handle_centers():
            clip = matrix @ np.array([center[0], center[1], center[2], 1.0], dtype=float)
            if clip[3] <= 1e-9:
                continue
            ndc_x = clip[0] / clip[3]
            ndc_y = clip[1] / clip[3]
            px = (ndc_x * 0.5 + 0.5) * w
            py = (1.0 - (ndc_y * 0.5 + 0.5)) * h
            out.append({"axis": axis, "side": side, "screen": [round(px, 1), round(py, 1)],
                        "radius_px": radius_px})
        return out

    def crop_hit(self, x: float, y: float, w: int, h: int) -> Optional[Dict]:
        """Pick the sphere handle nearest to the frame pixel (x, y)."""
        if self.volume is None or self.crop_box is None:
            return None
        w = max(1, int(w))
        h = max(1, int(h))
        handles = self.crop_handles(w, h)
        radius_px = handles[0]["radius_px"] if handles else 14.0
        threshold = max(16.0, radius_px * 1.9)
        best = None
        for handle in handles:
            hx, hy = handle["screen"]
            distance = math.hypot(hx - float(x), hy - float(y))
            if distance > threshold:
                continue
            if best is None or distance < best["_d"]:
                best = {"_d": distance, "axis": handle["axis"], "side": handle["side"],
                        "screen": [hx, hy], "radius_px": radius_px}
        if best is None:
            return None
        best.pop("_d", None)
        return best

    def set_crop_hover(self, hover: Optional[Dict]) -> Dict:
        self.crop_hover = hover
        self._update_highlight()
        return self.crop_state()

    # ------------------------------------------------------------------ dragging
    def crop_drag(self, x: float, y: float, w: int, h: int,
                  axis: str, side: str) -> Dict:
        """Slide one crop face so that it follows the mouse along its axis."""
        if self.volume is None or self.crop_box is None or axis not in "xyz":
            return self.crop_state()
        if side not in ("min", "max"):
            return self.crop_state()
        index = "xyz".index(axis)
        origin, direction = self._ray(float(x), float(y), int(w), int(h))
        if direction is None:
            return self.crop_state()
        box = self.crop_box
        center = [(box[0] + box[3]) * 0.5, (box[1] + box[4]) * 0.5, (box[2] + box[5]) * 0.5]
        face_value = box[index] if side == "min" else box[index + 3]
        base = np.array(center, dtype=float)
        base[index] = face_value
        unit = np.zeros(3, dtype=float)
        unit[index] = 1.0
        w0 = base - origin
        a = float(np.dot(unit, unit))
        b = float(np.dot(unit, direction))
        c = float(np.dot(direction, direction))
        d = float(np.dot(unit, w0))
        e = float(np.dot(direction, w0))
        denom = a * c - b * b
        if abs(denom) < 1e-6:
            return self.crop_state()          # axis almost parallel to the view ray
        t = (b * e - c * d) / denom
        new_value = face_value + t
        gap = max(1e-3, min(self.volume.spacing) * 1.2)
        lo, hi = self._volume_extent()
        if side == "min":
            new_value = max(lo[index], min(new_value, box[index + 3] - gap))
            box[index] = new_value
        else:
            new_value = max(box[index] + gap, min(new_value, hi[index]))
            box[index + 3] = new_value
        self.crop_box = self._clamp_box(box)
        self._apply_crop_box()
        self._update_box_actors()
        return self.crop_state()

    # ------------------------------------------------------------------ helpers
    def _volume_extent(self):
        nz, ny, nx = self.volume.shape_zyx
        sx, sy, sz = self.volume.spacing
        return [0.0, 0.0, 0.0], [(nx - 1) * sx, (ny - 1) * sy, (nz - 1) * sz]

    def _clamp_box(self, box):
        lo, hi = self._volume_extent()
        gap = max(1e-3, min(self.volume.spacing) * 1.2)
        out = [float(v) for v in box]
        for axis in range(3):
            a = max(lo[axis], min(out[axis], hi[axis]))
            b = max(lo[axis], min(out[axis + 3], hi[axis]))
            if b - a < gap:
                if a + gap <= hi[axis]:
                    b = a + gap
                else:
                    a = max(lo[axis], b - gap)
            out[axis], out[axis + 3] = a, b
        return out

    def _apply_crop_box(self) -> None:
        if self.volume is None or self.crop_box is None:
            return
        box = self.crop_box
        if not self.crop_state()["enabled"]:
            self.mapper.SetCropping(0)
            return
        self.mapper.SetCropping(1)
        self.mapper.SetCroppingRegionFlags(getattr(vtk, "VTK_CROP_SUBVOLUME", 0x00002000))
        self.mapper.SetCroppingRegionPlanes(
            box[0], max(box[3], box[0] + 1e-3),
            box[1], max(box[4], box[1] + 1e-3),
            box[2], max(box[5], box[2] + 1e-3),
        )

    def _update_box_actors(self) -> None:
        if self.crop_box is None:
            return
        b = self.crop_box
        x0, y0, z0, x1, y1, z1 = b[0], b[1], b[2], b[3], b[4], b[5]
        self.box_src.SetBounds(x0, x1, y0, y1, z0, z1)

        # constant handle size (based on the whole volume, not the shrinking box)
        diagonal = float(getattr(self, "volume_diag", 0.0)) or math.sqrt(
            (x1 - x0) ** 2 + (y1 - y0) ** 2 + (z1 - z0) ** 2)
        radius = max(1e-3, diagonal * 0.018)
        radius_changed = abs(radius - self.handle_radius) > 1e-6
        self.handle_radius = radius
        for (_, _, center), source, actor in zip(self._handle_centers(),
                                                 self.handle_sources, self.handle_actors):
            source.SetCenter(center[0], center[1], center[2])
            if radius_changed:
                source.SetRadius(radius)
            actor.SetVisibility(1 if (self.box_visible and self.box_faces_on) else 0)

        corners = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
                   (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
        points = self.box_edge_points
        points.SetNumberOfPoints(8)
        for i, corner in enumerate(corners):
            points.SetPoint(i, corner[0], corner[1], corner[2])
        points.Modified()
        lines = self.box_edge_lines
        lines.Reset()
        for a, c in ((0, 1), (1, 2), (2, 3), (3, 0),
                     (4, 5), (5, 6), (6, 7), (7, 4),
                     (0, 4), (1, 5), (2, 6), (3, 7)):
            lines.InsertNextCell(2)
            lines.InsertCellPoint(a)
            lines.InsertCellPoint(c)
        self.box_edges_pd.Modified()
        self._update_box_visibility()

    def _update_box_visibility(self) -> None:
        visible = bool(getattr(self, "box_visible", False))
        faces = visible and bool(getattr(self, "box_faces_on", True))
        self.box_edges_actor.SetVisibility(1 if visible else 0)
        self.box_faces_actor.SetVisibility(1 if faces else 0)
        for actor in self.handle_actors:
            actor.SetVisibility(1 if faces else 0)
        if visible:
            self._update_highlight()
        else:
            self.hl_actor.SetVisibility(0)

    def _update_highlight(self) -> None:
        hover = getattr(self, "crop_hover", None)
        interactive = (getattr(self, "box_visible", False)
                       and getattr(self, "box_faces_on", True))
        for (axis, side, _center), source, actor in zip(
                self._handle_centers(), self.handle_sources, self.handle_actors):
            hot = bool(hover and hover.get("axis") == axis and hover.get("side") == side
                       and interactive)
            if hot:
                actor.GetProperty().SetColor(1.0, 0.84, 0.32)
                source.SetRadius(self.handle_radius * 1.4)
            else:
                actor.GetProperty().SetColor(0.45, 0.92, 1.0)
                source.SetRadius(self.handle_radius)

        if not hover or not interactive or self.crop_box is None:
            self.hl_actor.SetVisibility(0)
            return
        b = self.crop_box
        axis = "xyz".index(hover["axis"])
        value = b[axis] if hover["side"] == "min" else b[axis + 3]
        if axis == 0:
            o, p1, p2 = (value, b[1], b[2]), (value, b[4], b[2]), (value, b[1], b[5])
        elif axis == 1:
            o, p1, p2 = (b[0], value, b[2]), (b[3], value, b[2]), (b[0], value, b[5])
        else:
            o, p1, p2 = (b[0], b[1], value), (b[3], b[1], value), (b[0], b[4], value)
        self.hl_plane.SetOrigin(*o)
        self.hl_plane.SetPoint1(*p1)
        self.hl_plane.SetPoint2(*p2)
        self.hl_plane.Update()
        self.hl_actor.SetVisibility(1)

    def _ray(self, x: float, y: float, w: int, h: int):
        cam = self.renderer.GetActiveCamera()
        eye = np.array(cam.GetPosition(), dtype=float)
        view = cam.GetViewTransformMatrix()
        rot = np.array([[view.GetElement(i, j) for j in range(3)] for i in range(3)])
        right = rot.T @ np.array([1.0, 0.0, 0.0])
        upv = rot.T @ np.array([0.0, 1.0, 0.0])
        forward = rot.T @ np.array([0.0, 0.0, -1.0])
        w = max(1, int(w))
        h = max(1, int(h))
        nx = 2.0 * (float(x) / w) - 1.0
        ny = 1.0 - 2.0 * (float(y) / h)
        aspect = float(w) / float(h)
        if cam.GetParallelProjection():
            half_h = float(cam.GetParallelScale())
            half_w = half_h * aspect
            origin = eye + right * (nx * half_w) + upv * (ny * half_h)
            direction = forward
        else:
            tan_half = math.tan(math.radians(cam.GetViewAngle()) * 0.5)
            direction = forward + right * (nx * tan_half * aspect) + upv * (ny * tan_half)
            origin = eye
        norm = float(np.linalg.norm(direction))
        if norm < 1e-9:
            return eye, None
        return origin, direction / norm

    # ------------------------------------------------------------------ camera
    def set_crosshair(self, x_mm: float, y_mm: float, z_mm: float,
                      center: Optional[float] = None, width: Optional[float] = None,
                      visible: Optional[bool] = None) -> None:
        """把 MPR 十字线（世界坐标 mm）投影成 VR 里的三条正交指示线。

        注意：这里收的是 **mm**，不是体素索引 —— MPR 用的是显示体（可能 1024³），
        VR 用的是下采样工作格（例如 512³），两套索引不能直接混用。
        """
        if visible is not None:
            self.slice_visible = bool(visible)
        if self.volume is None:
            for cross_actor in self.slice_actors:
                cross_actor.SetVisibility(0)
            self.cross_marker_actor.SetVisibility(0)
            return
        nz, ny, nx = self.volume.shape_zyx
        sx, sy, sz = self.volume.spacing
        x1, y1, z1 = (nx - 1) * sx, (ny - 1) * sy, (nz - 1) * sz
        xm = float(min(max(x_mm, 0.0), x1))
        ym = float(min(max(y_mm, 0.0), y1))
        zm = float(min(max(z_mm, 0.0), z1))
        self.slice_cross = (xm, ym, zm)
        # 指示线只在标本包围盒内画，避免三条线横穿整个空白体
        cb = self.content_bounds or (0.0, x1, 0.0, y1, 0.0, z1)
        bx0, bx1, by0, by1, bz0, bz1 = cb
        # 0: 矢状方向（沿 X）· 1: 冠状方向（沿 Y）· 2: 轴位方向（沿 Z）
        self.slice_lines[0].SetPoint1(min(bx0, xm), ym, zm)
        self.slice_lines[0].SetPoint2(max(bx1, xm), ym, zm)
        self.slice_lines[1].SetPoint1(xm, min(by0, ym), zm)
        self.slice_lines[1].SetPoint2(xm, max(by1, ym), zm)
        self.slice_lines[2].SetPoint1(xm, ym, min(bz0, zm))
        self.slice_lines[2].SetPoint2(xm, ym, max(bz1, zm))
        radius = max(1.2, (self.volume_diag or 100.0) * 0.006)
        self.cross_marker.SetRadius(radius)
        self.cross_marker.SetCenter(xm, ym, zm)
        show = 1 if self.slice_visible else 0
        for cross_actor in self.slice_actors:
            cross_actor.SetVisibility(show)
        self.cross_marker_actor.SetVisibility(show)

    def set_camera(self, position=None, focal=None, view_up=None, distance=None) -> None:
        """Absolute camera placement in world (mm) coordinates.

        Only the given parts are changed; ``distance`` moves the eye along the
        current view direction and is ignored when ``position`` is supplied.
        """
        cam = self.renderer.GetActiveCamera()
        if focal is not None:
            cam.SetFocalPoint(*[float(v) for v in focal])
        if view_up is not None:
            cam.SetViewUp(*[float(v) for v in view_up])
        if position is not None:
            cam.SetPosition(*[float(v) for v in position])
        elif distance is not None:
            foc = np.array(cam.GetFocalPoint(), dtype=float)
            pos = np.array(cam.GetPosition(), dtype=float)
            delta = pos - foc
            norm = float(np.linalg.norm(delta))
            if norm > 1e-9:
                cam.SetPosition(*(foc + delta / norm * float(distance)))
        cam.OrthogonalizeViewUp()
        self.renderer.ResetCameraClippingRange()

    def reset_camera(self) -> None:
        if self.volume is None:
            return
        bounds = getattr(self, "content_bounds", None)
        if bounds:
            self.renderer.ResetCamera(*bounds)
        else:
            self.renderer.ResetCamera()
        cam = self.renderer.GetActiveCamera()
        cam.Azimuth(38)
        cam.Elevation(24)
        cam.Zoom(1.02)
        self.renderer.ResetCameraClippingRange()

    def orbit(self, dazimuth: float, delevation: float) -> None:
        cam = self.renderer.GetActiveCamera()
        cam.Azimuth(float(dazimuth))
        cam.Elevation(float(delevation))
        cam.OrthogonalizeViewUp()
        self.renderer.ResetCameraClippingRange()

    def zoom(self, factor: float) -> None:
        factor = max(0.2, min(6.0, float(factor)))
        cam = self.renderer.GetActiveCamera()
        cam.Zoom(factor)
        self.renderer.ResetCameraClippingRange()

    def pan(self, dx_px: float, dy_px: float) -> None:
        cam = self.renderer.GetActiveCamera()
        h = max(1, float(self.last_size[1]))
        dist = cam.GetDistance()
        world_per_px = 2.0 * dist * math.tan(math.radians(cam.GetViewAngle()) / 2.0) / h
        pos = np.array(cam.GetPosition())
        foc = np.array(cam.GetFocalPoint())
        up = np.array(cam.GetViewUp())
        forward = foc - pos
        n = np.linalg.norm(forward)
        if n < 1e-9:
            return
        forward = forward / n
        right = np.cross(forward, up)
        rn = np.linalg.norm(right)
        if rn < 1e-9:
            return
        right = right / rn
        upv = np.cross(right, forward)
        delta = (-dx_px * right + dy_px * upv) * world_per_px
        cam.SetPosition(*(pos + delta))
        cam.SetFocalPoint(*(foc + delta))

    def camera_state(self) -> Dict:
        cam = self.renderer.GetActiveCamera()
        return {
            "position": list(cam.GetPosition()),
            "focal": list(cam.GetFocalPoint()),
            "view_up": list(cam.GetViewUp()),
            "distance": float(cam.GetDistance()),
            "view_angle": float(cam.GetViewAngle()),
            "parallel_scale": float(cam.GetParallelScale()),
        }

    def crosshair_state(self) -> Dict:
        """VR 侧真正收到的十字线位置（mm）与显隐，用于校验对齐。"""
        mm = self.slice_cross or (0.0, 0.0, 0.0)
        return {"mm": [round(float(v), 3) for v in mm],
                "visible": bool(self.slice_visible),
                "grid_shape": list(self.volume.shape_zyx) if self.volume is not None else []}

    def composite_matrix(self, w: int, h: int) -> np.ndarray:
        mat = self.renderer.GetActiveCamera().GetCompositeProjectionTransformMatrix(
            float(w) / max(1.0, float(h)), -1.0, 1.0)
        out = np.array([[mat.GetElement(i, j) for j in range(4)] for i in range(4)])
        return out

    # ------------------------------------------------------------------ render
    def render_jpeg(self, w: int, h: int, quality: int = 88) -> bytes:
        w, h = fit_size(w, h, 2400)      # keep the aspect ratio
        self.last_size = (w, h)
        self.rw.SetSize(w, h)
        self.rw.Render()
        self.w2i.Modified()
        self.w2i.Update()
        out = self.w2i.GetOutput()
        dims = out.GetDimensions()
        scalars = out.GetPointData().GetScalars()
        arr = numpy_support.vtk_to_numpy(scalars)
        if arr.ndim == 2:
            arr = arr.reshape(dims[1], dims[0], -1)
        else:
            arr = arr.reshape(dims[1], dims[0])
        arr = arr[::-1, :, :3]
        im = Image.fromarray(np.ascontiguousarray(arr).astype(np.uint8), mode="RGB")
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=int(quality), subsampling=0)
        return buf.getvalue()

    def render_rgb(self, w: int, h: int) -> np.ndarray:
        self.last_size = (int(w), int(h))
        self.rw.SetSize(self.last_size[0], self.last_size[1])
        self.rw.Render()
        self.w2i.Modified()
        self.w2i.Update()
        out = self.w2i.GetOutput()
        dims = out.GetDimensions()
        arr = numpy_support.vtk_to_numpy(out.GetPointData().GetScalars())
        arr = arr.reshape(dims[1], dims[0], -1)[::-1, :, :3]
        return np.ascontiguousarray(arr).astype(np.uint8)
