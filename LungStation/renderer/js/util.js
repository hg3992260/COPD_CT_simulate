/* Small helpers shared by the panes. */

export const $ = (sel, root = document) => root.querySelector(sel);

export function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

export function throttle(fn, ms) {
  let last = 0;
  let timer = null;
  let lastArgs = null;
  const run = () => {
    last = performance.now();
    timer = null;
    fn.apply(null, lastArgs);
  };
  const wrapped = (...args) => {
    lastArgs = args;
    const now = performance.now();
    const wait = ms - (now - last);
    if (wait <= 0) {
      if (timer) { clearTimeout(timer); timer = null; }
      run();
    } else if (!timer) {
      timer = setTimeout(run, wait);
    }
  };
  wrapped.flush = () => {
    if (timer) { clearTimeout(timer); run(); }
  };
  wrapped.cancel = () => {
    if (timer) { clearTimeout(timer); timer = null; }
  };
  return wrapped;
}

export function debounce(fn, ms) {
  let timer = null;
  return (...args) => {
    if (timer) clearTimeout(timer);
    timer = setTimeout(() => { timer = null; fn(...args); }, ms);
  };
}

export function loadImage(img, url) {
  return new Promise((resolve) => {
    let done = false;
    const finish = (ok) => {
      if (done) return;
      done = true;
      img.removeEventListener('load', onLoad);
      img.removeEventListener('error', onErr);
      resolve(ok);
    };
    const onLoad = () => finish(true);
    const onErr = () => finish(false);
    img.addEventListener('load', onLoad);
    img.addEventListener('error', onErr);
    img.src = url;
  });
}

export function fmtBytes(bytes) {
  if (!bytes) return '—';
  const gb = bytes / (1024 ** 3);
  if (gb >= 1) return `${gb.toFixed(1)} GB`;
  return `${(bytes / (1024 ** 2)).toFixed(0)} MB`;
}

export function fmtNum(v, digits = 0) {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  return Number(v).toFixed(digits);
}

export const AXIS_KEY = { axial: 'z', coronal: 'y', sagittal: 'x' };

export function axisDims(dims, axis) {
  const [nz, ny, nx] = dims;
  if (axis === 'axial') return { rows: ny, cols: nx, nz, ny, nx };
  if (axis === 'coronal') return { rows: nz, cols: nx, nz, ny, nx };
  return { rows: nz, cols: ny, nz, ny, nx };
}

/**
 * Physical size of one pixel on an MPR plane, in mm.
 * Mirrors Volume.pixel_spacing_for() in engine/faceatlas/volume.py — rows of a
 * coronal/sagittal slice run along z, which is much coarser than x/y, so the
 * two axes must never share one scale factor.
 */
export function planeSpacing(c, axis) {
  const s = (c && c.display_spacing) || [1, 1, 1];
  const ok = (v) => (Number.isFinite(v) && v > 0 ? v : 1);
  const sx = ok(Number(s[0]));
  const sy = ok(Number(s[1]));
  const sz = ok(Number(s[2]));
  if (axis === 'axial') return { rowMm: sy, colMm: sx };
  if (axis === 'coronal') return { rowMm: sz, colMm: sx };
  return { rowMm: sz, colMm: sy };
}

/** Mouse -> voxel conversion, mirroring engine/faceatlas/mpr.py geometry. */
export function pointToVoxel(geom, axis, px, py) {
  const sx = geom.scaleX || geom.scale;
  const sy = geom.scaleY || geom.scale;
  const col = clamp(Math.round((px - geom.offx) / sx - 0.5), 0, geom.cols - 1);
  const row = clamp(Math.round((py - geom.offy) / sy - 0.5), 0, geom.rows - 1);
  if (axis === 'axial') return { x: col, y: row };
  if (axis === 'coronal') return { x: col, z: geom.nz - 1 - row };
  return { y: col, z: geom.nz - 1 - row };
}

let toastTimer = null;

export function toast(text) {
  const el = document.querySelector('#toast');
  const label = document.querySelector('#toast-text');
  if (!el || !label) return;
  label.textContent = text;
  el.classList.add('show');
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    el.classList.remove('show');
    toastTimer = null;
  }, 2800);
}
