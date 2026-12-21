/* Face-Atlas Viewer — renderer entry point. */

import Xel from 'app://xel/xel.js';
import { EngineClient } from './engine.js';
import { Sidebar } from './sidebar.js';
import { MPRPane } from './mpr.js';
import { VRPane } from './vr.js';
import { clamp, debounce, throttle, toast } from './util.js';

const q = (sel) => document.querySelector(sel);

const app = {
  client: null,
  state: null,
  launch: null,
  frameCount: 0,
  pendingCase: '',
  stateInFlight: false,
};

const panes = {};
let sidebar = null;

// Exposed for the CDP harness / manual debugging in DevTools.
window.__fa = app;
app.panes = panes;

/* ------------------------------------------------------------------ bootstrap */
boot().catch((err) => {
  console.error(err);
  toast(`启动失败：${err.message || err}`);
  q('#st-engine').classList.add('bad');
});

async function boot() {
  bindWindowChrome();
  bindToolbar();
  bindPresetDismiss();
  bindWLBar();
  bindCropTool();
  bindMcp();
  bindKeyboard();

  const payload = await window.fa.engine();
  app.launch = payload.launch || {};
  app.client = new EngineClient(payload.info);
  wireEngineEvents();

  panes.vr = new VRPane(app, {
    body: q('#body-vr'),
    img: q('#img-vr'),
    canvas: q('#cv-vr'),
    empty: q('#empty-vr'),
    chip: q('#vr-chip'),
    hint: q('#vr-hint'),
    undo: q('#vr-tools [data-act="undo"]')
  });
  for (const axis of ['axial', 'coronal', 'sagittal']) {
    panes[axis] = new MPRPane(app, axis, {
      body: q(`#body-${axis}`),
      img: q(`#img-${axis}`),
      canvas: q(`#cv-${axis}`),
      empty: q(`#empty-${axis}`),
      sub: q(`#${axis}-sub`),
      axisTag: q(`#axis-${axis}`)
    });
  }
  sidebar = new Sidebar(app);

  app.state = await app.client.state();
  console.log('boot: launch=' + JSON.stringify(app.launch) + ' cases=' + (app.state.cases || []).length + ' loaded=' + app.state.loaded);
  applyState(app.state);
  window.__FA_LAYOUT__ = true;
  maybeReady();

  const want = app.launch.openCase;
  app.pendingOpen = want ? String(want) : '';
  console.log(`auto-open pending=${app.pendingOpen}`);

  setInterval(pollState, 900);
}

function maybeReady() {
  const s = app.state;
  if (!s) return;
  if (app.launch?.openCase) {
    if (s.loaded && app.frameCount >= 3) window.__FA_READY = true;
  } else if (window.__FA_LAYOUT__) {
    window.__FA_READY = true;
  }
}

function noteFrame() {
  app.frameCount += 1;
  maybeReady();
}

/* ------------------------------------------------------------------- helpers */
function errToast(err) {
  console.error(err);
  toast(String(err.message || err));
}

function call(op, args, opts = {}) {
  if (window.__FA_DEBUG) console.log(`call ${op} ${JSON.stringify(args || {}).slice(0, 160)}`);
  return app.client.call(op, args).catch((err) => {
    if (!opts.quiet) errToast(err);
    return null;
  });
}

let syncSoon = null;

function scheduleSync() {
  if (!syncSoon) syncSoon = throttle(() => pollState(), 220);
  syncSoon();
}

async function pollState() {
  if (app.stateInFlight || !app.client) return;
  app.stateInFlight = true;
  try {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 15000);
    let s;
    try {
      const res = await fetch(`${app.client.base}/api/state?t=${encodeURIComponent(app.client.token)}`,
        { cache: 'no-store', signal: ctrl.signal });
      s = (await res.json()).state;
    } finally {
      clearTimeout(timer);
    }
    if (!s) return;
    // Do not let a poll that raced ahead of an in-flight W/L drag snap the
    // sliders (and the MPR frames) back to a stale window.
    if (app.wlDragging || (app.wlEdgeAt && Date.now() - app.wlEdgeAt < 600)) {
      if (app.state?.wl) s.wl = app.state.wl;
    }
    app.state = s;
    applyState(s);
    maybeReady();
  } catch (err) {
    if (err.name !== 'AbortError') markEngine(false);
  } finally {
    app.stateInFlight = false;
  }
}

function applyState(s) {
  if (!s) return;
  const caseChanged = (app.lastCaseId || '') !== (s.case?.id || '');
  if (caseChanged) {
    app.lastCaseId = s.case?.id || '';
    const wsel = q('#sel-window');
    if (wsel && s.case) wsel.value = 'auto';   // engine auto-windows on load
  }
  syncStatus(s);
  syncBusy(s);
  syncSelects(s);
  syncWL(s);
  syncSkill(s);
  syncMcpChip(s);
  if (!q("#mcp-panel").hidden) syncMcpPanel(s);
  if (sidebar) sidebar.update(s);
  for (const key of Object.keys(panes)) panes[key].update(s);
  syncToolUI(s);
  maybeAutoOpen(s);
}

/** The sample list is produced by a background scan, so the requested case may
 *  not exist yet when the window boots — retry until it shows up. */
function maybeAutoOpen(s) {
  if (!app.pendingOpen || !s || s.loaded || s.busy?.active) return;
  const needle = app.pendingOpen.toLowerCase();
  const match = (s.cases || []).find((c) =>
    `${c.name} ${c.path} ${c.series}`.toLowerCase().includes(needle));
  if (!match) return;
  app.pendingOpen = '';
  console.log(`auto-open -> ${match.name}`);
  app.openCase(match.id);
}

/* --------------------------------------------------------------- window chrome */
function bindWindowChrome() {
  q('#btn-min').addEventListener('click', () => window.fa.win.minimize());
  q('#btn-max').addEventListener('click', () => window.fa.win.maximize());
  q('#btn-close').addEventListener('click', () => window.fa.win.close());

  q('#btn-shot').addEventListener('click', async () => {
    const file = await window.fa.saveShot();
    if (file) toast(`已保存截图：${file}`);
  });
  q('#btn-reset-all').addEventListener('click', resetAll);

  q('#skill-panel-btn').addEventListener('click', () => window.fa.openSkillWindow?.());

  const contact = q('#contact-pill');
  if (contact) {
    contact.addEventListener('click', async (ev) => {
      ev.preventDefault();                       // no mailto navigation inside the app
      const issues = contact.href;
      try {
        await window.fa.copyText(issues);
        toast(`已复制反馈地址 ${issues}`);
      } catch {
        toast(issues);
      }
    });
  }

  q('#btn-rescan').addEventListener('click', async () => {
    const root = app.state?.root || '';
    atlasKey=''
    await call('set_root', { root });
    toast('已重新扫描样本目录');
  });

  q('#btn-root').addEventListener('click', async () => {
    const dir = await window.fa.pickFolder();
    if (!dir) return;
    atlasKey=''
    await call('set_root', { root: dir });
    toast(`数据目录：${dir}`);
  });

  window.fa.onWindowState?.(({ maximized }) => {
    q('#btn-max').querySelector('span').textContent = maximized ? '❐' : '▢';
  });
  window.fa.onEngineExit?.((payload) => {
    markEngine(false);
    toast(`引擎已退出 (code ${payload.code})`);
  });
}

function markEngine(ok) {
  q('#st-engine').classList.toggle('bad', !ok);
}

function wireEngineEvents() {
  app.client.connect((payload) => {
    if (!payload) return;
    if (payload.type === 'log') {
      // keep the console useful without flooding the UI
      if (!/engine/i.test(payload.text)) scheduleSync();
      return;
    }
    if (payload.type === 'progress') {
      const bar = q('#busy-bar');
      if (bar) bar.value = String(payload.pct || 0);
      const text = q('#busy-text');
      if (text && payload.text) text.textContent = payload.text;
      q('#st-progress').textContent = payload.text || '';
      return;
    }
    if (payload.type === 'busy') {
      if (!payload.active) scheduleSync();
      return;
    }
    scheduleSync();
  });
}

/* -------------------------------------------------------------------- toolbar */
const TOOL_LABELS = {};

/**
 * VR 预设下拉的「点哪都能收」：
 * Xel 只在内置 backdrop 被点中时才关菜单，而我们把菜单钉成了 810×487 的大面板
 * （覆盖了 VR 视图左上角），点在面板自身的留白/列间隙上时既不选条目也不关菜单，
 * 看起来就是"点击鼠标不能缩回"。这里补三件事：
 *   1) 点菜单里非条目区域 → 收起
 *   2) Esc → 收起
 *   3) 点菜单/触发器以外的任何位置（capture 阶段兜底） → 收起
 */
function bindPresetDismiss() {
  const sel = q('#sel-preset');
  const menu = sel?.querySelector('x-menu');
  if (!sel || !menu) return;
  const isOpen = () => menu.hasAttribute('opened');
  // menu.close() 只关菜单，Xel 自己那条路径才会移除 x-backdrop；
  // 不一起收掉的话会留下一层 opacity:0 但 pointer-events:auto 的透明遮罩，
  // 整个界面都点不动（再点触发器也打不开）。
  const close = () => {
    if (!isOpen()) return;
    try { menu.close(); } catch { /* ignore */ }
    const bd = document.querySelector('x-backdrop');
    if (bd) {
      try { bd.hide(false); } catch { try { bd.remove(); } catch { /* ignore */ } }
    }
  };
  document.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape') close();
  });
  // capture 阶段处理：面板留白/列间隙上的 pointerdown 直接吃掉并收起，
  // 否则 Xel 会把它当成"菜单内点击"而保持打开。收起后紧跟的 click 也要吞掉，
  // 不然 Xel 的 click 处理器会把菜单又打开一次（表现为"点了没反应"）。
  let swallowNextClick = false;
  document.addEventListener('pointerdown', (ev) => {
    if (!isOpen()) return;
    const t = ev.target;
    const inMenu = menu.contains(t);
    const inSel = sel.contains(t);
    if (inMenu && t.closest('x-menuitem')) return;      // 真条目交给 Xel 选择并关闭
    if (inMenu) {
      ev.stopPropagation();
      swallowNextClick = true;
      close();
      return;
    }
    if (!inSel) close();                                // 面板以外：兜底收起
  }, true);
  document.addEventListener('click', (ev) => {
    if (!swallowNextClick) return;
    swallowNextClick = false;
    // 只放行触发器本身（及其非菜单子元素）；菜单是 x-select 的子节点，
    // 不能用 sel.contains 一刀切，否则菜单里的点击会漏给 Xel 并把菜单重新打开。
    if (sel.contains(ev.target) && !menu.contains(ev.target)) return;
    ev.stopPropagation();
    ev.preventDefault();
  }, true);
}

function bindToolbar() {
  q('#sw-crosshair').addEventListener('toggle', (ev) => {
    app.crosshairVisible = ev.target.toggled;
    call('crosshair_visible', { visible: ev.target.toggled });
    scheduleSync();
  });

  q('#sel-window').addEventListener('change', async (ev) => {
    const name = ev.target.value;
    await call('window_preset', { name });
    scheduleSync();
  });

  q('#sel-preset').addEventListener('change', async (ev) => {
    const name = ev.target.value;
    await call('vr_preset', { name });
    panes.vr?.schedule();
    scheduleSync();
  });

  q('#mpr-zoom').addEventListener('click', (ev) => {
    const btn = ev.target.closest('x-button');
    if (!btn) return;
    const action = btn.getAttribute('value');
    if (action === 'fit') {
      for (const axis of ['axial', 'coronal', 'sagittal']) app.resetMPR(axis);
      return;
    }
    const factor = action === 'in' ? 1.25 : 1 / 1.25;
    for (const axis of ['axial', 'coronal', 'sagittal']) app.mprZoom(axis, factor);
  });

  // VR tool buttons
  const tools = q('#vr-tools');
  tools.addEventListener('click', (ev) => {
    const toolBtn = ev.target.closest('[data-tool]');
    const actBtn = ev.target.closest('[data-act]');
    if (toolBtn) {
      const tool = toolBtn.dataset.tool;
      const next = (app.state?.vr.tool === tool) ? 'none' : tool;
      // optimistic so the next drag already uses the new tool, but let the
      // engine toggle the crop box before asking for a new frame
      call('vr_tool', { tool: next }).then(() => {
        panes.vr?.schedule();
        if (next === 'crop') app.refreshCropHandles();
      });
      if (app.state) {
        app.state.vr.tool = next;
        if (next !== 'crop' && app.state.vr.crop) app.state.vr.crop.hover = null;
        applyState(app.state);
      }
      if (next === 'erase') q('#brush-size').value = app.state?.vr.brush_radius || 14;
      scheduleSync();
      return;
    }
    if (!actBtn) return;
    const act = actBtn.dataset.act;
    if (act === 'undo') {
      call('vr_undo');
      scheduleSync();
    } else if (act === 'reset') {
      app.vrReset();
    }
  });

  q('#cut-mode').addEventListener('click', (ev) => {
    const btn = ev.target.closest('x-button');
    if (!btn) return;
    call('vr_tool', { tool: 'cut', mode: btn.getAttribute('value') });
    scheduleSync();
  });

  q('#brush-size').addEventListener('change', (ev) => {
    const radius = Number(ev.target.value) || 14;
    q('#brush-val').textContent = `${radius}px`;
    call('vr_tool', { tool: 'erase', radius });
    scheduleSync();
  });

  q('#tf-reset').addEventListener('click', () => app.resetTF());
}

/* --------------------------------------------------------- window / level bar */
const WL_CENTER_RANGE = [-1000, 5000];
const WL_WIDTH_RANGE = [20, 8000];

function bindWLBar() {
  const centerEl = q('#wl-center');
  const widthEl = q('#wl-width');
  const centerNum = q('#wl-center-num');
  const widthNum = q('#wl-width-num');

  // continuous drag -> throttled engine updates (kept ~30 fps so the three
  // MPR panes can actually keep up with the pointer)
  const push = throttle((center, width) => app.setWindow(center, width), 32);

  const begin = () => { app.wlDragging = true; };
  const end = () => {
    app.wlDragging = false;
    app.wlEdgeAt = Date.now();
    push.flush();
    scheduleSync();
  };
  centerEl.addEventListener('changestart', begin);
  centerEl.addEventListener('changeend', end);
  widthEl.addEventListener('changestart', begin);
  widthEl.addEventListener('changeend', end);

  centerEl.addEventListener('change', () => {
    app.wlEdgeAt = Date.now();
    push(Number(centerEl.value), Number(widthEl.value));
  });
  widthEl.addEventListener('change', () => {
    app.wlEdgeAt = Date.now();
    push(Number(centerEl.value), Number(widthEl.value));
  });

  centerNum.addEventListener('change', () => {
    const v = Number(centerNum.value);
    if (!Number.isFinite(v)) return;
    app.wlEdgeAt = Date.now();
    app.setWindow(clamp(v, -4000, 20000), Number(widthEl.value));
    scheduleSync();
  });
  widthNum.addEventListener('change', () => {
    const v = Number(widthNum.value);
    if (!Number.isFinite(v) || v <= 0) return;
    app.wlEdgeAt = Date.now();
    app.setWindow(Number(centerEl.value), clamp(v, 1, 40000));
    scheduleSync();
  });

  q('#btn-wl-auto').addEventListener('click', async () => {
    await call('window_preset', { name: 'auto' });
    const wsel = q('#sel-window');
    if (wsel) wsel.value = 'auto';
    scheduleSync();
  });
}

function syncWL(s) {
  if (!s) return;
  const centerEl = q('#wl-center');
  const widthEl = q('#wl-width');
  const centerNum = q('#wl-center-num');
  const widthNum = q('#wl-width-num');
  if (!centerEl) return;

  const loaded = Boolean(s.loaded);
  for (const el of [centerEl, widthEl, centerNum, widthNum]) el.disabled = !loaded;

  const center = Math.round(Number(s.wl.center));
  const width = Math.round(Number(s.wl.width));
  if (!app.wlDragging) {
    const cv = Math.round(clamp(center, WL_CENTER_RANGE[0], WL_CENTER_RANGE[1]));
    const wv = Math.round(clamp(width, WL_WIDTH_RANGE[0], WL_WIDTH_RANGE[1]));
    if (Math.abs(Number(centerEl.value) - cv) >= 0.5) centerEl.value = cv;
    if (Math.abs(Number(widthEl.value) - wv) >= 0.5) widthEl.value = wv;
  }
  if (document.activeElement !== centerNum && Math.round(Number(centerNum.value)) !== center) {
    centerNum.value = center;
  }
  if (document.activeElement !== widthNum && Math.round(Number(widthNum.value)) !== width) {
    widthNum.value = width;
  }
}

function syncToolUI(s) {
  if (!s) return;
  const loaded = Boolean(s.loaded);
  const tool = loaded ? s.vr.tool : 'none';
  for (const btn of document.querySelectorAll('#vr-tools [data-tool]')) {
    btn.classList.toggle('active', btn.dataset.tool === tool);
    btn.disabled = !loaded;
  }
  for (const btn of document.querySelectorAll('#vr-tools [data-act]')) {
    if (btn.dataset.act === 'undo') btn.disabled = !loaded || !s.vr.ops.can_undo;
    else btn.disabled = !loaded;
  }
  q('#extra-cut').hidden = tool !== 'cut';
  q('#extra-erase').hidden = tool !== 'erase';
  q('#extra-tf').hidden = tool !== 'tf';
  q('#extra-crop').hidden = tool !== 'crop';
  q('#vr-extra').hidden = !['cut', 'erase', 'tf', 'crop'].includes(tool);

  const crop = s.vr.crop || { enabled: false };
  const chip = q('#vr-crop-chip');
  chip.hidden = !(loaded && crop.enabled);
  let cropText = '拖动六面体任一面调整范围';
  if (crop.size_mm) {
    const [sx, sy, sz] = crop.size_mm;
    cropText = crop.enabled
      ? `范围 ${sx.toFixed(0)} × ${sy.toFixed(0)} × ${sz.toFixed(0)} mm`
      : `未裁剪 · 全范围 ${sx.toFixed(0)} × ${sy.toFixed(0)} × ${sz.toFixed(0)} mm`;
  }
  if (q('#crop-readout').textContent !== cropText) q('#crop-readout').textContent = cropText;
  q('#body-vr').classList.toggle('vr-tool-cursor-grab', Boolean(crop.hover) && tool === 'crop');
  for (const btn of document.querySelectorAll('#cut-mode x-button')) {
    const on = btn.getAttribute('value') === s.vr.cut_mode;
    btn.toggleAttribute('toggled', on);
  }
  const brush = q('#brush-size');
  if (Number(brush.value) !== Number(s.vr.brush_radius)) brush.value = s.vr.brush_radius;
  q('#brush-val').textContent = `${Math.round(s.vr.brush_radius)}px`;
  const tf = s.vr.tf || { offset: 0, gain: 1 };
  const tfText = `偏移 ${Math.round(tf.offset)} HU · ${Math.round(tf.gain * 100)}%`;
  if (q('#tf-readout').textContent !== tfText) q('#tf-readout').textContent = tfText;
  q('#vr-sub').textContent = s.case ? `${s.case.display_dims?.[0] ?? 0}×${s.case.display_dims?.[1] ?? 0}×${s.case.display_dims?.[2] ?? 0} 体素` : '';
}

function syncSelects(s) {
  const wsel = q('#sel-window');
  const wlKey = `${s.presets?.window?.length || 0}`;
  if (wsel.dataset.filled !== wlKey) {
    wsel.dataset.filled = wlKey;
    const menu = wsel.querySelector('x-menu');
    const items = [{ value: 'auto', label: '自动' }]
      .concat((s.presets?.window || []).map((p) => ({ value: p.name, label: `${p.label} (C${p.center}/W${p.width})` })))
      .concat([{ value: 'custom', label: '手动' }]);
    menu.replaceChildren(...items.map((it) => {
      const mi = document.createElement('x-menuitem');
      mi.setAttribute('value', it.value);
      const lab = document.createElement('x-label');
      lab.textContent = it.label;
      mi.appendChild(lab);
      return mi;
    }));
  }

  const psel = q('#sel-preset');
  const pKey = (s.presets?.vr || []).map((p) => p.name).join(',');
  if (psel.dataset.filled !== pKey) {
    psel.dataset.filled = pKey;
    const menu = psel.querySelector('x-menu');
    menu.replaceChildren(...(s.presets?.vr || []).map((p) => {
      const mi = document.createElement('x-menuitem');
      mi.setAttribute('value', p.name);
      const lab = document.createElement('x-label');
      lab.textContent = p.label;
      mi.appendChild(lab);
      return mi;
    }));
  }
  if (s.loaded) psel.value = s.vr.preset;
  else if (!psel.value) psel.value = s.presets?.vr?.[0]?.name || 'overview';

  const sw = q('#sw-crosshair');
  if (sw.toggled !== s.crosshair_visible) sw.toggled = s.crosshair_visible;
  if (!wsel.value) wsel.value = 'soft';
}

let atlasKey=''
function syncStatus(s) {
  const cases=(s.cases||[]).filter(c=>c.kind!=='vg'&&(!c.modality||c.modality==='CT'))
  const active=cases.find(c=>c.id===s.case?.id&&c.path===s.case?.path)
  window.atlasUid=active?.uid||''
  window.atlasFolder=active?.path||''
  const root=s.root||''
  const key=JSON.stringify([root,...cases.map(c=>[c.id,c.uid,c.path,c.files])])
  window.lungAtlas={root,cases,active}
  if(key!==atlasKey){
    atlasKey=key
    window.dispatchEvent(new Event('atlas-directory'))
  }
  const c = s.case;
  q('#tb-case').textContent = c ? `${c.name}` : '未加载样本';
  q('#tb-count').textContent = `${(s.cases || []).length} 样本`;
  q('#tb-dims').textContent = c && c.display_dims ? `${c.display_dims.join(' × ')}` : '';
  q('#st-case').textContent = c ? `${c.name} · ${c.files} 层` : 'Med-Atlas Viewer';
  q('#st-dims').textContent = c && c.display_dims
    ? `${c.display_dims.join('×')} · ${(c.display_spacing || []).map((v) => v.toFixed(3)).join('/')} mm`
    : '—';
  q('#st-wl').textContent = s.loaded
    ? `C ${Math.round(s.wl.center)} · W ${Math.round(s.wl.width)}`
    : '—';
  q('#st-progress').textContent = s.busy?.active ? (s.busy.text || '') : '';
  syncMem(s);
}

let memNoteShown = '';

function syncMem(s) {
  const mem = s?.mem;
  const el = q('#st-mem');
  if (!el || !mem) return;
  const rssGb = (mem.rss_mb || 0) / 1024;
  const budgetGb = (mem.budget_mb || 0) / 1024 || 12;
  const pct = mem.usage_pct || (budgetGb ? (rssGb / budgetGb) * 100 : 0);
  el.textContent = `内存 ${rssGb.toFixed(1)} / ${budgetGb.toFixed(0)} GB`;
  el.classList.toggle('warn', pct >= 75 && pct < 90);
  el.classList.toggle('bad', pct >= 90);
  el.title = [
    `引擎 RSS ${rssGb.toFixed(2)} GB / 预算 ${budgetGb.toFixed(0)} GB`,
    mem.display_mb ? `显示体 ${Math.round(mem.display_mb)} MB ${mem.display_dims ? `(${mem.display_dims.join('×')})` : ''}` : '',
    mem.vr_mb ? `VR 体 ${Math.round(mem.vr_mb)} MB` : '',
    mem.pipeline_max_voxels ? `流水线上限 ${(mem.pipeline_max_voxels / 1e6).toFixed(1)} M 体素` : ''
  ].filter(Boolean).join('\n');

  const note = (mem.notes || [])[0] || '';
  if (note && note !== memNoteShown) {
    memNoteShown = note;
    toast(note);
  }
  if (!note) memNoteShown = '';
}

function syncSkill(s) {
  const pill = q('#skill-pill');
  if (!pill || !s) return;
  const skill = s.skill || {};
  const step = skill.defaults?.depth_mm ?? 0.5;
  pill.classList.toggle('active', Boolean(skill.active));
  pill.disabled = !s.loaded || app.skillBusy;
  if (skill.active) {
    pill.title = `face-atlas 面壳剥离已开启：深度 ${skill.depth_mm} mm · 阈值 ${skill.info?.threshold_hu ?? '—'} HU · `
      + `去除 ${skill.info?.shell_volume_mm3 ?? 0} mm³\n点击恢复；Shift+点击再加深 ${step} mm`;
  } else {
    pill.title = 'face-atlas 技能 · Stage 1a 表面壳剥离（Otsu 掩膜 + 形态学腐蚀 0.5 mm，不改数据）\n'
      + `点击开启；Shift+点击直接加深 ${step} mm`;
  }
}
function syncBusy(s) {
  const busy = s.busy || {};
  const kinds = ['load', 'scan', 'cut', 'erase', 'undo', 'skill', 'convert'];
  const show = Boolean(busy.active) && kinds.includes(busy.kind);
  q('#busy-load').hidden = !show;
  q('#busy-text').textContent = busy.text || '';
  const bar = q('#busy-bar');
  bar.value = String(Math.max(0, Math.min(100, busy.pct || 0)));
  if (busy.kind === 'load' && s.case) app.pendingCase = s.case.id;
  if (!busy.active) app.pendingCase = '';
}

/* ------------------------------------------------------------- VR crop (faces) */

/** Apply an engine crop payload: box state + cached handle screen positions. */
function applyCropPayload(res) {
  const s = app.state;
  if (!s || !res) return null;
  if (res.crop) s.vr.crop = { ...res.crop, visible: s.vr.tool === 'crop' };
  if (res.handles) panes.vr?.setCropHandles(res.handles, res.frame);
  applyState(s);
  return res;
}

app.refreshCropHandles = function refreshCropHandles() {
  const img = q('#img-vr');
  const w = img?.naturalWidth || 900;
  const h = img?.naturalHeight || 700;
  call('vr_crop_handles', { ref_w: w, ref_h: h }, { quiet: true })
    .then((res) => { if (res) panes.vr?.setCropHandles(res.handles, res.frame); });
};
function bindCropTool() {
  q('#crop-clear').addEventListener('click', () => app.clearCrop());
  q('#vr-crop-chip').addEventListener('click', () => app.clearCrop());
}

/** Pick the crop face under a frame pixel; resolves to {axis, side} or null. */
app.cropPick = function cropPick(x, y, refW, refH) {
  if (!app.client) return Promise.resolve(null);
  return app.client.call('vr_crop_hit', { x, y, ref_w: refW, ref_h: refH })
    .then((res) => (res && res.hit) || null)
    .catch(() => null);
};

let cropDragBusy = false;
let cropDragQueue = null;

/** Slide one face; the engine keeps the box and returns the new state.
 *  Requests are coalesced: while one is in flight the latest pointer position
 *  is queued, so dragging stays continuous instead of stacking up. */
app.cropDragMove = function cropDragMove(x, y, refW, refH, axis, side) {
  const s = app.state;
  if (!s || !s.loaded || !app.client) return;
  const point = { x, y, refW, refH, axis, side };
  if (cropDragBusy) {
    cropDragQueue = point;
    return;
  }
  cropDragBusy = true;

  const run = (p) => {
    app.client.call('vr_crop_drag',
      { x: p.x, y: p.y, ref_w: p.refW, ref_h: p.refH, axis: p.axis, side: p.side })
      .then((res) => {
        if (!res || !res.crop) return;
        applyCropPayload(res);
        panes.vr?.schedule();
      })
      .catch(() => { /* ignore transient errors while dragging */ })
      .finally(() => {
        cropDragBusy = false;
        const next = cropDragQueue;
        cropDragQueue = null;
        if (next) run(next);
      });
  };
  run(point);
};

/** Hover highlight for the face under the pointer. */
app.cropHover = function cropHover(x, y, refW, refH) {
  const s = app.state;
  if (!s || !s.loaded || !app.client) return Promise.resolve(null);
  const before = JSON.stringify((s.vr.crop && s.vr.crop.hover) || null);
  return app.client.call('vr_crop_hover', { x, y, ref_w: refW, ref_h: refH })
    .then((res) => {
      if (!res || !res.crop) return null;
      if (res.handles) panes.vr?.setCropHandles(res.handles, res.frame);
      const after = JSON.stringify(res.crop.hover || null);
      if (before !== after) {
        s.vr.crop = { ...res.crop, visible: s.vr.tool === 'crop' };
        applyState(s);
        panes.vr?.schedule();
      }
      return res.crop.hover || null;
    })
    .catch(() => null);
};

app.clearCrop = function clearCrop() {
  const s = app.state;
  if (!s || !s.loaded) return;
  call('vr_crop', { reset: true }, { quiet: true }).then((res) => {
    if (res && res.crop) applyCropPayload(res);
    panes.vr?.schedule();
  });
};

/* --------------------------------------------------------------------- actions */
app.stateId = () => app.state?.case?.id || '';

app.openCase = async function openCase(id) {
  app.pendingCase = id;
  if (sidebar) sidebar.render(app.state);
  await call('open_case', { id });
  scheduleSync();
};

app.setCrosshair = function setCrosshair(vo) {
  const s = app.state;
  if (!s || !s.loaded) return;
  const dims = s.case.display_dims;
  const cur = s.crosshair;
  const next = {
    x: clamp(Math.round(vo.x ?? cur.x), 0, dims[2] - 1),
    y: clamp(Math.round(vo.y ?? cur.y), 0, dims[1] - 1),
    z: clamp(Math.round(vo.z ?? cur.z), 0, dims[0] - 1)
  };
  if (next.x === cur.x && next.y === cur.y && next.z === cur.z) return;
  s.crosshair = next;
  applyState(s);
  call('set_crosshair', next, { quiet: true });
};

app.setWindow = function setWindow(center, width) {
  const s = app.state;
  if (!s || !s.loaded) return;
  const c = clamp(Number(center) || 0, -4000, 20000);
  const w = clamp(Number(width) || 1, 1, 40000);
  if (Math.abs(s.wl.center - c) < 0.01 && Math.abs(s.wl.width - w) < 0.01) return;
  s.wl = { center: c, width: w };
  applyState(s);
  const wsel = q('#sel-window');
  if (wsel) wsel.value = 'custom';
  call('set_window', { center: c, width: w }, { quiet: true });
};

app.page = function page(axis, delta) {
  const s = app.state;
  if (!s || !s.loaded) return;
  const key = { axial: 'z', coronal: 'y', sagittal: 'x' }[axis];
  const counts = { axial: s.case.display_dims[0], coronal: s.case.display_dims[1], sagittal: s.case.display_dims[2] };
  const cur = s.crosshair[key];
  const next = clamp(cur + delta, 0, counts[axis] - 1);
  if (next === cur) return;
  s.crosshair[key] = next;
  applyState(s);
  call('page', { axis, delta: next - cur }, { quiet: true });
};

app.mprZoom = function mprZoom(axis, factor) {
  const s = app.state;
  if (!s || !s.loaded) return;
  const view = s.mpr[axis];
  view.zoom = clamp(view.zoom * factor, 0.4, 10);
  applyState(s);
  call('mpr_zoom', { axis, zoom: view.zoom }, { quiet: true });
};

app.mprPan = function mprPan(axis, dx, dy) {
  const s = app.state;
  if (!s || !s.loaded) return;
  const view = s.mpr[axis];
  view.pan = [view.pan[0] + dx, view.pan[1] + dy];
  applyState(s);
  call('mpr_pan', { axis, dx, dy }, { quiet: true });
};

app.resetMPR = function resetMPR(axis) {
  call('mpr_reset', { axis }, { quiet: true });
  const s = app.state;
  if (!s) return;
  const axes = axis ? [axis] : ['axial', 'coronal', 'sagittal'];
  for (const a of axes) { s.mpr[a] = { zoom: 1, pan: [0, 0] }; }
  applyState(s);
};

app.vrOrbit = function vrOrbit(azimuth, elevation) {
  call('vr_orbit', { azimuth, elevation }, { quiet: true }).then(() => panes.vr?.schedule());
};

app.vrZoom = function vrZoom(factor) {
  call('vr_zoom', { factor }, { quiet: true }).then(() => panes.vr?.schedule());
};

app.vrPan = function vrPan(dx, dy) {
  call('vr_pan', { dx, dy }, { quiet: true }).then(() => panes.vr?.schedule());
};

app.vrReset = function vrReset() {
  call('vr_reset', {}, { quiet: true }).then(() => panes.vr?.schedule());
};

/** Interactive transfer-function drag: slide along HU + opacity gain. */
app.setTF = function setTF(offset, gain) {
  const s = app.state;
  if (!s || !s.loaded) return;
  const o = clamp(Number(offset) || 0, -1800, 3000);
  const g = clamp(Number.isFinite(Number(gain)) ? Number(gain) : 1, 0.02, 2.5);
  s.vr.tf = { offset: o, gain: g };
  applyState(s);
  call('vr_tf', { offset: o, gain: g }, { quiet: true }).then(() => panes.vr?.schedule());
};

app.resetTF = function resetTF() {
  const s = app.state;
  if (!s || !s.loaded) return;
  s.vr.tf = { offset: 0, gain: 1 };
  applyState(s);
  call('vr_tf', { reset: true }, { quiet: true }).then(() => panes.vr?.schedule());
};

app.applyCut = async function applyCut(points, refW, refH, mode) {
  const res = await call('vr_cut', { points, ref_w: refW, ref_h: refH, mode });
  if (res && res.started === false) toast(res.reason || '无法执行切割');
  scheduleSync();
};

app.applyErase = async function applyErase(points, refW, refH) {
  const radius = app.state?.vr.brush_radius || 14;
  const res = await call('vr_erase', { points, ref_w: refW, ref_h: refH, radius });
  if (res && res.started === false) toast(res.reason || '无法执行擦除');
  scheduleSync();
};

app.noteFrame = noteFrame;

function undoVR() {
  call('vr_undo');
  scheduleSync();
}

/* ------------------------------------------------ face-atlas skill (bundle) */
app.skillBusy = false;

/** Toggle / deepen the face-atlas Stage 1a surface-shell strip.
 *  内嵌 tab 里已去掉 skill 胶囊，入口只剩 MCP 的 fa_skill_strip 与分工况面板。 */
async function runSkillStrip(deepen) {
  const s = app.state;
  const pill = q('#skill-pill');
  if (!s || !s.loaded) {
    toast('请先在左侧选择样本，再运行 face_atlas_skill');
    return;
  }
  if (app.skillBusy) return;
  app.skillBusy = true;
  if (pill) pill.disabled = true;

  const skill = s.skill || { active: false, depth_mm: 0 };
  const maxDepth = skill.defaults?.max_depth_mm || 6;
  const step = skill.defaults?.depth_mm || 0.5;
  let payload;
  if (!skill.active) {
    payload = { depth_mm: step };
  } else if (deepen) {
    payload = { depth_mm: Math.min(maxDepth, (skill.depth_mm || step) + step) };
  } else {
    payload = { reset: true };
  }

  try {
    const res = await call('skill_strip', payload);
    if (res && res.skill) {
      s.skill = res.skill;
      applyState(s);
      const info = res.skill.info || {};
      if (res.skill.active) {
        toast(`face-atlas 面壳剥离 ${res.skill.depth_mm} mm · 阈值 ${info.threshold_hu ?? '—'} HU · `
          + `去除 ${info.shell_volume_mm3 ?? 0} mm³（${info.removed_fraction ?? 0}%）`);
      } else {
        toast('face-atlas 面壳剥离已撤销');
      }
      panes.vr?.schedule();
    }
  } finally {
    app.skillBusy = false;
    if (pill) pill.disabled = false;
    scheduleSync();
  }
}

function resetAll() {
  app.vrReset();
  for (const axis of ['axial', 'coronal', 'sagittal']) app.resetMPR(axis);
}

function toggleCrosshair() {
  const sw = q('#sw-crosshair');
  sw.toggled = !sw.toggled;
  call('crosshair_visible', { visible: sw.toggled });
  scheduleSync();
}

/* ----------------------------------------------------- single-pane ("full") mode */
app.focusPane = '';

app.togglePaneFocus = function togglePaneFocus(axis) {
  const viewer = q('#viewer');
  if (!viewer) return;
  const next = app.focusPane === axis ? '' : axis;
  app.focusPane = next;
  viewer.classList.toggle('is-pane-focused', Boolean(next));
  for (const el of viewer.children) {
    el.classList.toggle('is-focused', Boolean(next) && el.id === `pane-${next}`);
  }
  document.querySelectorAll('.pane-focus').forEach((btn) => btn.remove());
  if (next) {
    const head = q(`#pane-${next}`)?.querySelector('.pane-head');
    if (head) {
      const btn = document.createElement('button');
      btn.className = 'pane-focus';
      btn.textContent = '⤡ 还原四视图';
      btn.title = '再次双击该视图，或按 Esc 还原';
      btn.addEventListener('click', (ev) => {
        ev.stopPropagation();
        app.togglePaneFocus(next);
      });
      head.appendChild(btn);
    }
  }
  // let the panes re-measure and re-render at their new size
  requestAnimationFrame(() => {
    requestAnimationFrame(() => {
      for (const key of Object.keys(panes)) panes[key].schedule();
    });
  });
  scheduleSync();
};

/* ------------------------------------------------------------ MCP status */
function escapeText(text) {
  return String(text ?? '').replace(/[&<>"']/g, (m) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]
  ));
}

function bindMcp() {
  q('#st-mcp').addEventListener('click', () => {
    const panel = q('#mcp-panel');
    panel.hidden = !panel.hidden;
    if (!panel.hidden) syncMcpPanel(app.state);
  });
  q('#mp-close').addEventListener('click', () => { q('#mcp-panel').hidden = true; });
  q('#mp-copy').addEventListener('click', async () => {
    const info = app.state?.mcp || {};
    const text = [
      `endpoint: ${info.endpoint || '(engine 未启动)'}`,
      `tools: ${info.tools || 0}`,
      `resources: ${info.resources || 0}`,
      `stdio: ${info.stdio || 'python -m faceatlas.mcp_stdio'}`
    ].join('\n');
    try {
      await window.fa.copyText(text);
      toast('MCP 连接信息已复制到剪贴板');
    } catch {
      toast('复制失败');
    }
  });
}

function syncMcpChip(s) {
  const mcp = s?.mcp;
  const chip = q('#st-mcp');
  if (!chip || !mcp) return;
  const live = Boolean(mcp.connected);
  chip.classList.toggle('live', live);
  q('#st-mcp-text').textContent = live
    ? `已连接 · ${mcp.calls} 次调用`
    : `就绪 · ${mcp.tools} 工具`;
  chip.title = live
    ? `MCP 智能体正在操作（累计 ${mcp.calls} 次调用）\n点击查看调用日志与连接信息`
    : `MCP 服务已就绪：${mcp.tools} 个工具 / ${mcp.resources || 0} 个资源\n点击查看连接信息`;
}

function syncMcpPanel(s) {
  const mcp = s?.mcp;
  if (!mcp) return;
  q('#mp-meta').textContent = `${mcp.tools} 工具 · ${mcp.resources || 0} 资源 · ${mcp.calls} 次调用`;

  const rows = (mcp.log || []).slice().reverse().map((call) => `
    <div class="mp-row ${call.ok ? '' : 'mp-bad'}">
      <span class="mp-time">${escapeText(call.time || '')}</span>
      <span class="mp-tool">${escapeText(call.tool || '')}</span>
      <span class="mp-ms">${call.ms != null ? Number(call.ms).toFixed(1) + ' ms' : ''}</span>
      <span class="mp-args">${escapeText(call.args || '')}${call.summary ? ' → ' + escapeText(call.summary) : ''}</span>
    </div>`).join('');

  const el = q('#mp-log');
  if (el.dataset.html !== rows) {
    el.innerHTML = rows || '<div class="mp-row"><span class="mp-args">还没有 MCP 调用；智能体连接后每次 tools/call 都会实时显示在这里。</span></div>';
    el.dataset.html = rows;
  }
  q('#mp-hint').textContent = mcp.endpoint
    ? mcp.endpoint
    : '智能体可通过 MCP 读取并操作：样本 / 窗宽窗位 / MPR / VR / 切割 / 擦除 / 裁剪 / 技能';
}

/* ------------------------------------------------------------------- keyboard */
function bindKeyboard() {
  window.addEventListener('keydown', (ev) => {
    const tag = (document.activeElement?.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'textarea' || document.activeElement?.isContentEditable) return;

    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'z') {
      ev.preventDefault();
      undoVR();
      return;
    }
    switch (ev.key) {
      case 'Escape': {
        if (app.focusPane) app.togglePaneFocus(app.focusPane);
        call('vr_tool', { tool: 'none' }).then(() => panes.vr?.schedule());
            scheduleSync();
        break;
      }
      case 'c':
      case 'C':
        toggleCrosshair();
        break;
      case 'r':
      case 'R':
        resetAll();
        break;
      case 'u':
      case 'U':
        undoVR();
        break;
      default: {
        const n = Number(ev.key);
        if (n >= 1 && n <= 8 && app.state?.loaded) {
          const preset = app.state.presets?.vr?.[n - 1];
          if (preset) {
            call('vr_preset', { name: preset.name });
            panes.vr?.schedule();
            scheduleSync();
          }
        }
      }
    }
  });
}
