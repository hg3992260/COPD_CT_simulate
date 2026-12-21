/* MPR pane: one of the three synced multiplanar views. */

import { axisDims, clamp, loadImage, planeSpacing, pointToVoxel, throttle } from './util.js';

const AXIS_TAG = {
  axial: 'X → · Y ↓',
  coronal: 'X → · Z ↑',
  sagittal: 'Y → · Z ↑'
};

export class MPRPane {
  constructor(app, axis, els) {
    this.app = app;
    this.axis = axis;
    this.els = els;
    this.key = '';
    this.inflight = false;
    this.dirtyAfter = false;
    this.frames = 0;
    this.mode = null;
    this.dragStart = null;
    this.cursor = { x: 0, y: 0 };

    this.sendCrosshair = throttle((vo) => this.app.setCrosshair(vo), 40);
    this.sendWindow = throttle((c, w) => this.app.setWindow(c, w), 45);
    // The engine pans in *render* pixels (pane size x devicePixelRatio), while
    // pointer deltas arrive in CSS pixels.
    this.sendPan = throttle((dx, dy) => {
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      this.app.mprPan(this.axis, dx * dpr, dy * dpr);
    }, 40);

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
    if (!loaded) {
      this.els.sub.textContent = '';
      return;
    }
    const info = this.headerInfo(state);
    if (info) {
      this.els.sub.textContent = `${info.index + 1}/${info.count} · ${info.mm.toFixed(1)} mm`;
    }
    this.els.axisTag.textContent = AXIS_TAG[this.axis];

    const key = JSON.stringify([
      state.wl, state.crosshair, state.crosshair_visible,
      state.mpr[this.axis], state.case.display_dims,
      state.vr.crop.enabled ? [state.vr.crop.x, state.vr.crop.y, state.vr.crop.z] : null
    ]);
    if (key !== this.key) {
      this.key = key;
      this.schedule();
    }
  }

  /** Slice index / position derived from the shared crosshair (never stale). */
  headerInfo(state) {
    const dims = state.case?.display_dims;
    const spacing = state.case?.display_spacing;
    if (!dims) return null;
    const map = {
      axial: { key: 'z', dim: 0, sp: 2 },
      coronal: { key: 'y', dim: 1, sp: 1 },
      sagittal: { key: 'x', dim: 2, sp: 0 }
    }[this.axis];
    const index = state.crosshair[map.key];
    const count = dims[map.dim];
    const mm = spacing ? index * spacing[map.sp] : 0;
    return { index, count, mm };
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
    const w = Math.round(rect.width * dpr);
    const h = Math.round(rect.height * dpr);
    this.inflight = true;
    try {
      const url = this.app.client.frameUrl(this.axis, w, h, `${state.rev || 0}-${Date.now()}`);
      const ok = await loadImage(this.els.img, url);
      if (ok) {
        this.frames += 1;
        this.app.noteFrame();
      }
    } catch {
      /* engine not ready yet */
    } finally {
      this.inflight = false;
    }
    if (this.dirtyAfter) {
      this.dirtyAfter = false;
      this.schedule();
    }
  }

  // ----------------------------------------------------------------- geometry
  geometry() {
    const state = this.app.state;
    if (!state || !state.case || !state.case.display_dims) return null;
    const dims = state.case.display_dims;
    const { rows, cols } = axisDims(dims, this.axis);
    const rect = this.els.body.getBoundingClientRect();
    const view = state.mpr[this.axis] || { zoom: 1, pan: [0, 0] };
    const zoom = view.zoom || 1;
    const pan = view.pan || [0, 0];
    const { rowMm, colMm } = planeSpacing(state.case, this.axis);
    const ppm = Math.min(rect.width / (cols * colMm), rect.height / (rows * rowMm)) * zoom;
    const scaleX = ppm * colMm;
    const scaleY = ppm * rowMm;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    return {
      nz: dims[0], ny: dims[1], nx: dims[2],
      rows, cols, zoom, scale: scaleX, scaleX, scaleY, rowMm, colMm,
      offx: (rect.width - cols * scaleX) / 2 + pan[0] / dpr,
      offy: (rect.height - rows * scaleY) / 2 + pan[1] / dpr,
      width: rect.width, height: rect.height
    };
  }

  localPoint(ev) {
    const rect = this.els.body.getBoundingClientRect();
    return { x: ev.clientX - rect.left, y: ev.clientY - rect.top };
  }

  // ------------------------------------------------------------------ events
  bind() {
    const body = this.els.body;
    body.addEventListener('contextmenu', (e) => e.preventDefault());

    body.addEventListener('pointerdown', (e) => {
      const geom = this.geometry();
      if (!geom || !this.app.state?.loaded) return;
      body.setPointerCapture(e.pointerId);
      const p = this.localPoint(e);
      this.dragStart = p;
      if (e.button === 0) {
        this.mode = 'crosshair';
        this.applyCrosshair(p, geom);
      } else if (e.button === 2) {
        this.mode = 'window';
        this.wlStart = {
          x: p.x, y: p.y,
          center: this.app.state.wl.center,
          width: this.app.state.wl.width
        };
      } else if (e.button === 1) {
        this.mode = 'pan';
        e.preventDefault();
      }
    });

    body.addEventListener('pointermove', (e) => {
      const p = this.localPoint(e);
      this.cursor = p;
      if (!this.mode) return;
      const geom = this.geometry();
      if (!geom) return;
      if (this.mode === 'crosshair') {
        this.applyCrosshair(p, geom);
      } else if (this.mode === 'window') {
        const dx = p.x - this.wlStart.x;
        const dy = p.y - this.wlStart.y;
        const width = clamp(this.wlStart.width * Math.exp(dx / 220), 20, 9000);
        const center = clamp(this.wlStart.center - dy * (this.wlStart.width / 700), -2500, 7000);
        this.sendWindow(center, width);
      } else if (this.mode === 'pan') {
        const dx = p.x - (this.dragStart?.x ?? p.x);
        const dy = p.y - (this.dragStart?.y ?? p.y);
        this.dragStart = p;
        this.sendPan(dx, dy);
      }
    });

    const end = (e) => {
      if (this.mode === 'pan') this.sendPan.flush();
      this.mode = null;
      try { body.releasePointerCapture(e.pointerId); } catch { /* noop */ }
    };
    body.addEventListener('pointerup', end);
    body.addEventListener('pointercancel', end);
    body.addEventListener('pointerleave', () => {
      if (this.mode === 'crosshair') this.mode = null;
    });

    body.addEventListener('wheel', (e) => {
      if (!this.app.state?.loaded) return;
      e.preventDefault();
      if (e.ctrlKey || e.metaKey) {
        const factor = e.deltaY < 0 ? 1.15 : 1 / 1.15;
        this.app.mprZoom(this.axis, factor);
        return;
      }
      const step = e.shiftKey ? 10 : 1;
      const delta = e.deltaY < 0 ? step : -step;
      this.app.page(this.axis, delta);
    }, { passive: false });

    body.addEventListener('dblclick', (e) => {
      // double-click = maximize this pane; Shift+double-click = reset the view
      if (e.shiftKey) this.app.resetMPR(this.axis);
      else this.app.togglePaneFocus(this.axis);
    });
  }

  applyCrosshair(p, geom) {
    const vo = pointToVoxel(geom, this.axis, p.x, p.y);
    this.sendCrosshair(vo);
  }
}
