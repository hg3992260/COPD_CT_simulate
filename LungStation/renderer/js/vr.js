/* VR pane: VTK volume rendering frame + camera / cut / erase interactions. */

import { clamp, loadImage, throttle } from './util.js';

export class VRPane {
  constructor(app, els) {
    this.app = app;
    this.els = els;
    this.key = '';
    this.inflight = false;
    this.dirtyAfter = false;
    this.frames = 0;
    this.mode = null;
    this.tool = 'none';
    this.path = [];
    this.hover = null;
    this.lastPan = null;

    this.orbitSend = throttle((az, el) => this.app.vrOrbit(az, el), 16);
    this.panSend = throttle((dx, dy) => this.app.vrPan(dx, dy), 16);
    this.tfSend = throttle((offset, gain) => this.app.setTF(offset, gain), 30);

    this.cropHoverSend = throttle((x, y, refW, refH) => {
      this.app.cropHover(x, y, refW, refH).then((hit) => {
        if (hit && hit.screen) {
          const { s } = this.frameScale();
          this.lastCropHover = {
            axis: hit.axis, side: hit.side,
            x: hit.screen[0] / s, y: hit.screen[1] / s,
            r: (hit.radius_px || 14) / s
          };
        } else {
          this.lastCropHover = null;
    this.cropHandles = [];
    this.quick = 1;
        }
      }).catch(() => { /* ignore */ });
    }, 130);
    this.lastCropHover = null;
    this.cropHandles = [];
    this.quick = 1;

    this.bind();
    this.ro = new ResizeObserver(() => this.schedule());
    this.ro.observe(els.body);
  }

  // -------------------------------------------------------------------- update
  update(state) {
    const loaded = Boolean(state.loaded && state.case);
    this.els.empty.hidden = loaded;
    this.els.img.classList.toggle('is-empty', !loaded);
    this.els.body.classList.toggle('is-empty', !loaded);
    this.tool = loaded ? state.vr.tool : 'none';

    const presetLabel = (state.presets?.vr || []).find((p) => p.name === state.vr.preset)?.label || '';
    this.els.chip.hidden = !loaded;
    this.els.chip.textContent = presetLabel;

    const ops = state.vr.ops;
    this.els.undo.disabled = !ops.can_undo;
    this.els.body.classList.toggle('vr-tool-cursor-erase', this.tool === 'erase');
    this.els.body.classList.toggle('vr-tool-cursor-tf', this.tool === 'tf');
    this.els.hint.textContent = this.tool === 'cut'
      ? '切割：拖出多边形（松手生效，Shift 反向）'
      : this.tool === 'erase'
        ? '擦除：按住左键涂抹（松手生效）'
        : this.tool === 'tf'
          ? '传递函数：左键左右拖动移阈值 · 上下拖动改不透明度 · 双击重置'
          : this.tool === 'crop'
            ? '裁剪：拖动面上的圆球调整范围（Shift 拖对面）· 空白处左键旋转 · 滚轮缩放'
            : '左键旋转 · 滚轮缩放 · 右键平移 · 双击放大';

    if (!loaded) {
      this.clearPreview();
      return;
    }

    const cam = state.vr.camera || {};
    const crop = state.vr.crop || {};
    const key = JSON.stringify([
      cam.position, cam.focal, cam.view_angle, state.vr.preset, ops.count,
      state.vr.tf?.offset, state.vr.tf?.gain,
      crop.enabled, crop.box, crop.visible,
      crop.hover ? [crop.hover.axis, crop.hover.side] : null,
      state.crosshair?.x, state.crosshair?.y, state.crosshair?.z, state.crosshair_visible,
      state.case.display_dims
    ]);
    if (key !== this.key) {
      this.key = key;
      this.schedule();
    }
  }

  beginQuick() {
    // keep drag frames around 0.37 MP: smooth in the 2x2 grid and when maximised
    const rect = this.els.body.getBoundingClientRect();
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const px = Math.max(1, rect.width * dpr) * Math.max(1, rect.height * dpr);
    const target = 720 * 520;
    this.quick = Math.max(0.3, Math.min(0.62, Math.sqrt(target / px)));
  }

  /** Cache handle positions (CSS px) from an engine crop payload. */
  setCropHandles(handles, frame) {
    const rect = this.els.body.getBoundingClientRect();
    if (!frame || !frame[0] || !frame[1] || !rect.width) {
      this.cropHandles = [];
      return;
    }
    const sx = rect.width / frame[0];
    const sy = rect.height / frame[1];
    this.cropHandles = (handles || []).map((h) => ({
      axis: h.axis,
      side: h.side,
      x: h.screen[0] * sx,
      y: h.screen[1] * sy,
      r: (h.radius_px || 14) * sx
    }));
  }

  cropHandleAt(x, y) {
    let best = null;
    for (const h of this.cropHandles || []) {
      const d = Math.hypot(h.x - x, h.y - y);
      if (d > Math.max(22, h.r * 1.8)) continue;
      if (!best || d < best.d) best = { ...h, d };
    }
    return best;
  }

  endQuick() {
    if (this.quick === 1) return;
    this.quick = 1;
    this.schedule();
  }

  schedule() {
    if (this.raf) return;
    this.raf = requestAnimationFrame(() => {
      this.raf = null;
      this.refresh();
    });
  }

  async refresh() {
    const state = this.app.state;
    if (!state || !state.loaded) return;
    if (this.inflight) {
      this.dirtyAfter = true;
      return;
    }
    const rect = this.els.body.getBoundingClientRect();
    if (rect.width < 16 || rect.height < 16) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const q = this.quick || 1;
    this.inflight = true;
    try {
      const url = this.app.client.frameUrl('vr', rect.width * dpr * q, rect.height * dpr * q, `${state.rev || 0}-${Date.now()}`);
      const ok = await loadImage(this.els.img, url);
      if (ok) { this.frames += 1; this.app.noteFrame(); }
    } catch {
      /* ignore */
    } finally {
      this.inflight = false;
    }
    if (this.dirtyAfter) {
      this.dirtyAfter = false;
      this.schedule();
    }
  }

  // ------------------------------------------------------------------ helpers
  localPoint(ev) {
    const rect = this.els.body.getBoundingClientRect();
    return { x: ev.clientX - rect.left, y: ev.clientY - rect.top, rect };
  }

  frameScale() {
    const img = this.els.img;
    const rect = this.els.body.getBoundingClientRect();
    const nw = img.naturalWidth || 0;
    const s = nw > 0 && rect.width > 0 ? nw / rect.width : Math.min(2, window.devicePixelRatio || 1);
    return { s, refW: Math.round(rect.width * s), refH: Math.round(rect.height * s) };
  }

  // ------------------------------------------------------------------- events
  bind() {
    const body = this.els.body;
    const OVERLAYS = '.vr-tools, .crop-panel, .vr-extra, .busy, .pane-empty, .vr-hint';
    body.addEventListener('contextmenu', (e) => e.preventDefault());

    body.addEventListener('pointerdown', (e) => {
      if (e.target.closest && e.target.closest(OVERLAYS)) return;
      if (!this.app.state?.loaded) return;
      const { x, y } = this.localPoint(e);
      body.setPointerCapture(e.pointerId);
      if (e.button === 0 && this.tool === 'crop') {
        // Handles are hit-tested locally (positions cached from the engine), so
        // grabbing is instant at any pane size, including the maximised view.
        const hit = this.cropHandleAt(x, y);
        if (hit) {
          const { refW, refH } = this.frameScale();
          this.cropPress = {
            refW, refH, active: true, released: false,
            axis: hit.axis,
            side: e.shiftKey ? (hit.side === 'min' ? 'max' : 'min') : hit.side
          };
          this.beginQuick();
          return;
        }
        // fall through: plain orbit
      }
      if (e.button === 0 && this.tool === 'tf') {
        const tf = this.app.state?.vr?.tf || { offset: 0, gain: 1 };
        this.mode = 'tf';
        this.beginQuick();
        this.tfStart = {
          x, y,
          offset: Number(tf.offset) || 0,
          gain: Number.isFinite(Number(tf.gain)) ? Number(tf.gain) : 1
        };
        return;
      }
      if (e.button === 0 && (this.tool === 'cut' || this.tool === 'erase')) {
        this.mode = 'draw';
        this.path = [{ x, y }];
        this.pointCount = 1;
        this.drawPreview();
        return;
      }
      if (e.button === 0) {
        this.mode = 'orbit';
        this.lastOrbit = { x, y };
      } else if (e.button === 2) {
        this.mode = 'pan';
        this.lastPan = { x, y };
      } else if (e.button === 1) {
        this.mode = 'pan';
        this.lastPan = { x, y };
        e.preventDefault();
      }
    });

    body.addEventListener('pointermove', (e) => {
      const { x, y } = this.localPoint(e);
      const press = this.cropPress;
      if (press && press.active) {
        // the displayed frame may shrink while dragging (quick render mode),
        // so always convert with the *current* frame size
        const { s, refW, refH } = this.frameScale();
        this.app.cropDragMove(x * s, y * s, refW, refH, press.axis, press.side);
        return;
      }
      if (!this.mode) {
        if (this.tool === 'erase') {
          this.hover = { x, y };
          this.drawPreview();
        } else if (this.tool === 'crop' && !press) {
          const { s, refW, refH } = this.frameScale();
          this.cropHoverSend(x * s, y * s, refW, refH);
        }
        return;
      }
      if (this.mode === 'orbit') {
        if (!this.lastOrbit) this.lastOrbit = { x, y };
        const dx = x - this.lastOrbit.x;
        const dy = y - this.lastOrbit.y;
        this.lastOrbit = { x, y };
        if (dx || dy) this.orbitSend(-dx * 0.42, dy * 0.42);
      } else if (this.mode === 'pan') {
        if (!this.lastPan) this.lastPan = { x, y };
        const dx = x - this.lastPan.x;
        const dy = y - this.lastPan.y;
        this.lastPan = { x, y };
        const { s } = this.frameScale();
        this.panSend(dx * s, -dy * s);
      } else if (this.mode === 'draw') {
        const prev = this.path[this.path.length - 1];
        if (!prev || Math.hypot(x - prev.x, y - prev.y) >= 1.6) {
          this.path.push({ x, y });
        }
        this.drawPreview();
      } else if (this.mode === 'tf') {
        const dx = x - this.tfStart.x;
        const dy = y - this.tfStart.y;
        const offset = this.tfStart.offset + dx * 2.0;
        const gain = this.tfStart.gain - dy / 300;
        this.tfSend(offset, gain);
      }
    });

    const finish = (e, cancelled) => {
      if (this.mode === 'orbit') this.orbitSend.flush();
      if (this.mode === 'pan') this.panSend.flush();
      if (this.mode === 'tf') {
        this.tfSend.flush();
        this.endQuick();
      }
      const press = this.cropPress;
      if (press) {
        press.released = true;
        this.cropPress = null;
        if (press.active) this.endQuick();
      }
      const wasDrawing = this.mode === 'draw';
      this.mode = null;
      this.lastPan = null;
      try { body.releasePointerCapture(e.pointerId); } catch { /* noop */ }
      if (wasDrawing) this.commitDraw(Boolean(cancelled));
    };
    body.addEventListener('pointerup', (e) => finish(e, false));
    body.addEventListener('pointercancel', (e) => finish(e, true));
    body.addEventListener('pointerleave', () => {
      if (this.mode) return;
      this.hover = null;
      this.drawPreview();
    });

    body.addEventListener('wheel', (e) => {
      if (e.target.closest && e.target.closest(OVERLAYS)) return;
      if (!this.app.state?.loaded) return;
      e.preventDefault();
      const factor = e.deltaY < 0 ? 1.08 : 1 / 1.08;
      this.app.vrZoom(factor);
    }, { passive: false });

    body.addEventListener('dblclick', (e) => {
      // double-click = maximize this pane; Shift+double-click = pane reset
      if (e.shiftKey) {
        if (this.tool === 'tf') this.app.resetTF();
        else this.app.vrReset();
      } else {
        this.app.togglePaneFocus('vr');
      }
    });
  }

  commitDraw(shiftKey) {
    const pts = this.path.slice();
    this.path = [];
    this.drawPreview();
    if (!pts.length) return;
    const { s, refW, refH } = this.frameScale();
    const scaled = pts.map((p) => [p.x * s, p.y * s]);
    if (this.tool === 'cut') {
      if (pts.length < 3) return;
      const mode = shiftKey ? 'outside' : (this.app.state?.vr.cut_mode || 'inside');
      this.app.applyCut(scaled, refW, refH, mode);
    } else if (this.tool === 'erase') {
      this.app.applyErase(scaled, refW, refH);
    }
  }

  // ------------------------------------------------------------------ preview
  clearPreview() {
    const cv = this.els.canvas;
    const ctx = cv.getContext('2d');
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, cv.width, cv.height);
  }

  drawPreview() {
    const cv = this.els.canvas;
    const rect = this.els.body.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    const wantW = Math.max(1, Math.round(rect.width * dpr));
    const wantH = Math.max(1, Math.round(rect.height * dpr));
    if (cv.width !== wantW || cv.height !== wantH) {
      cv.width = wantW;
      cv.height = wantH;
    }
    const ctx = cv.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, rect.width, rect.height);

    const radius = this.app.state?.vr?.brush_radius || 14;
    const color = this.tool === 'erase' ? '244,63,94' : '56,189,248';

    if (this.hover && this.tool === 'erase' && !this.mode) {
      ctx.beginPath();
      ctx.arc(this.hover.x, this.hover.y, radius, 0, Math.PI * 2);
      ctx.strokeStyle = `rgba(${color},0.8)`;
      ctx.lineWidth = 1;
      ctx.stroke();
    }

    if (this.mode !== 'draw' || this.path.length < 2) return;

    if (this.tool === 'cut') {
      ctx.beginPath();
      ctx.moveTo(this.path[0].x, this.path[0].y);
      for (const p of this.path.slice(1)) ctx.lineTo(p.x, p.y);
      ctx.closePath();
      ctx.fillStyle = `rgba(${color},0.16)`;
      ctx.fill();
      ctx.strokeStyle = `rgba(${color},0.95)`;
      ctx.lineWidth = 1.4;
      ctx.setLineDash([5, 4]);
      ctx.stroke();
      ctx.setLineDash([]);
    } else {
      ctx.beginPath();
      ctx.moveTo(this.path[0].x, this.path[0].y);
      for (const p of this.path.slice(1)) ctx.lineTo(p.x, p.y);
      ctx.strokeStyle = `rgba(${color},0.35)`;
      ctx.lineWidth = radius * 2;
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(this.path[this.path.length - 1].x, this.path[this.path.length - 1].y, radius, 0, Math.PI * 2);
      ctx.strokeStyle = `rgba(${color},0.9)`;
      ctx.lineWidth = 1.2;
      ctx.stroke();
    }
  }
}
