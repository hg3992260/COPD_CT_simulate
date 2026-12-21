/* Standalone face-atlas skill window: live pipeline + processing history. */

import { EngineClient } from './engine.js';

const q = (sel) => document.querySelector(sel);

let client = null;
let lastSig = '';
let pollTimer = null;
let selectedRec = null;      // null = live / current run
let lastState = null;

boot().catch((err) => {
  console.error(err);
  toast(`启动失败：${err.message || err}`);
});

async function boot() {
  const payload = await window.fa.engine();
  client = new EngineClient(payload.info);
  bindChrome();
  bindControls();
  q('#sk-profile').value = 'face';
  await tick();
  pollTimer = setInterval(tick, 900);
  window.addEventListener('beforeunload', () => clearInterval(pollTimer));
}

/* ------------------------------------------------------------------- chrome */
function bindChrome() {
  q('#sk-close').addEventListener('click', () => window.close());
  q('#sk-pin').addEventListener('click', async () => {
    const on = await window.fa.toggleAlwaysOnTop?.();
    q('#sk-pin').classList.toggle('active', Boolean(on));
    q('#sk-pin').title = on ? '已置顶（点击取消）' : '始终置顶';
  });
}

function bindControls() {
  q('#sk-run').addEventListener('click', runPipeline);
  q('#sk-stop').addEventListener('click', () => client.call('skill_pipeline_stop'));
  q('#sk-tabs').addEventListener('change', syncTabs);
  q('#sk-open-dir').addEventListener('click', () => {
    const dir = q('#sk-open-dir').dataset.dir;
    if (dir) window.fa.openPath?.(dir);
    else toast('还没有输出目录');
  });
  q('#sk-live').addEventListener('click', () => selectRecord(null));
  q('#sk-hist-btn').addEventListener('click', (ev) => { ev.stopPropagation(); toggleHistPop(); });
  document.addEventListener('click', (ev) => {
    if (!q('#sk-hist-pop').hidden && !ev.target.closest('#sk-hist-pop, #sk-hist-btn')) toggleHistPop(false);
  });
  document.addEventListener('keydown', (ev) => { if (ev.key === 'Escape') toggleHistPop(false); });
  syncTabs();
}

function syncTabs() {
  const value = q('#sk-tabs').value || 'report';
  q('#sk-frame').hidden = value !== 'report';
  q('#sk-stats').hidden = value !== 'stats';
  q('#sk-files').hidden = value !== 'files';
}

function setTab(value) {
  q('#sk-tabs').value = value;
  syncTabs();
}

async function runPipeline() {
  const profile = q('#sk-profile').value || 'face';
  const maxVoxels = Number(q('#sk-maxvox').value) || 50000000;
  const res = await client.call('skill_pipeline_start', { profile, max_voxels: maxVoxels })
    .catch((err) => ({ started: false, reason: err.message }));
  if (res && res.started === false) toast(res.reason || '无法启动流水线');
  else { toast('流水线已启动（后台运行）'); selectRecord(null); }
  tick();
}

/* -------------------------------------------------------------------- poll */
async function tick() {
  try {
    const s = await client.state();
    lastState = s;
    render(s);
  } catch {
    q('#sk-status').textContent = '引擎未连接';
    q('#sk-status').classList.add('error');
  }
}

function render(state) {
  const p = state.pipeline || {};
  const running = Boolean(p.running);
  const status = q('#sk-status');
  status.classList.toggle('running', running);
  status.classList.toggle('error', Boolean(p.error));
  status.textContent = running
    ? `${(p.pct || 0).toFixed(0)}% · ${p.message || p.stage}`
    : p.error ? `失败：${p.error}` : ((p.files || []).length ? '已完成' : '未运行');

  q('#sk-progress').value = String(running ? (p.pct || 0) : ((p.files || []).length ? 100 : 0));
  q('#sk-run').disabled = running || !state.loaded;
  q('#sk-stop').hidden = !running;
  q('#sk-open-dir').disabled = !p.out_dir;
  q('#sk-open-dir').dataset.dir = (selectedRec?.out_dir) || p.out_dir || '';
  q('#sk-meta').textContent = state.loaded
    ? `${state.case?.name || ''}${p.input?.voxels ? ` · ${(p.input.voxels / 1e6).toFixed(1)}M 体素` : ''}`
    : '主窗口未加载样本';

  const order = (p.stages || []).map((st) => st.id);
  const current = order.indexOf(p.stage);
  const html = (p.stages || []).map((st, i) => {
    const cls = !running && (p.files || []).length ? 'done'
      : current > i ? 'done' : current === i ? 'active' : '';
    return `<div class="st ${cls}"><i></i>${escapeText(st.label)}</div>`;
  }).join('');
  if (q('#sk-stages').dataset.html !== html) {
    q('#sk-stages').innerHTML = html;
    q('#sk-stages').dataset.html = html;
  }

  const logEl = q('#sk-log');
  const text = (p.log || []).join('\n');
  if (logEl.textContent !== text) {
    logEl.textContent = text || '流水线日志…';
    logEl.scrollTop = logEl.scrollHeight;
  }

  renderHistory(state);

  const sig = JSON.stringify([p.finished, (p.files || []).map((f) => f.name)]);
  if (!selectedRec && !running && (p.files || []).length && sig !== lastSig) {
    lastSig = sig;
    showLive(p);
  }
}

/* ----------------------------------------------------------------- history */
/** Capsule in the top-left corner + a floating list of capsule rows. */
function renderHistory(state) {
  const records = state.history || [];
  q('#sk-hist-count').textContent = String(records.length);
  q('#sk-hist-btn').classList.toggle('on-record', Boolean(selectedRec));

  const list = q('#sk-hist-list');
  const html = records.map((rec) => {
    const active = selectedRec && selectedRec.id === rec.id;
    const status = rec.status === 'ok' ? 'ok' : rec.status === 'stopped' ? 'stop' : 'err';
    const badge = rec.status === 'ok' ? '完成' : rec.status === 'stopped' ? '中止' : '失败';
    const files = rec.file_count ?? (rec.files || []).length;
    const dur = rec.duration_s != null ? `${Number(rec.duration_s).toFixed(1)} s` : '';
    return `<div class="hist-pill ${active ? 'active' : ''}" data-id="${escapeText(rec.id)}">
      <div class="hp-top">
        <span class="hp-time">${escapeText((rec.time || '').slice(5))}</span>
        <span class="hp-method">${escapeText(rec.label || rec.method || '')}</span>
      </div>
      <div class="hp-side"><span class="badge ${status}">${badge}</span></div>
      <div class="hp-sub"><b>${escapeText(rec.case_name || '—')}</b></div>
      <div class="hp-meta">${files ? `${files} 产物` : '渲染层'}${dur ? ` · ${dur}` : ''}</div>
    </div>`;
  }).join('');
  if (list.dataset.html !== html) {
    list.innerHTML = html
      || '<div class="hp-empty">还没有处理记录，运行一次流水线或面壳剥离就会出现在这里。</div>';
    list.dataset.html = html;
    list.querySelectorAll('.hist-pill[data-id]').forEach((el) => {
      el.addEventListener('click', () => {
        const rec = records.find((r) => r.id === el.dataset.id);
        if (rec) selectRecord(rec);
      });
    });
  }
}

function toggleHistPop(force) {
  const pop = q('#sk-hist-pop');
  const open = force === undefined ? pop.hidden : Boolean(force);
  pop.hidden = !open;
  q('#sk-hist-btn').classList.toggle('open', open);
}

async function selectRecord(rec) {
  if (rec && !Array.isArray(rec.files)) {
    const full = await client.call('skill_history_get', { id: rec.id })
      .then((r) => r && r.record).catch(() => null);
    if (full) rec = full;
  }
  selectedRec = rec;
  q('#sk-live').classList.toggle('active', Boolean(rec));
  if (rec) toggleHistPop(false);
  renderHistory(lastState || {});

  if (!rec) {
    const p = lastState?.pipeline;
    if (p) showLive(p);
    return;
  }
  q('#sk-open-dir').dataset.dir = rec.out_dir || '';

  if (rec.method !== 'pipeline') {
    // shell-strip record: render-only, no artifacts
    q('#sk-frame').src = 'about:blank';
    q('#sk-stats').innerHTML = stripCard(rec);
    q('#sk-files').innerHTML = '<div style="color:var(--muted)">面壳剥离只作用在渲染层，没有文件产物。</div>';
    setTab('stats');
    return;
  }

  const files = rec.files || [];
  const report = files.find((f) => f.kind === 'html');
  q('#sk-frame').src = report ? fileUrl(rec, report.name) : 'about:blank';
  q('#sk-stats').innerHTML = '<div style="color:var(--muted)">统计读取中…</div>';
  q('#sk-stats').innerHTML = await statsHtml(rec);
  renderFiles(rec.out_dir, files);
  setTab('report');
}

function showLive(p) {
  selectedRec = null;
  const report = (p.files || []).find((f) => f.kind === 'html');
  q('#sk-frame').src = report ? fileUrl(null, report.name) : 'about:blank';
  q('#sk-stats').innerHTML = statsHtmlFromSummary(p.summary);
  renderFiles(p.out_dir, p.files || []);
  q('#sk-live').classList.remove('active');
}

/* ----------------------------------------------------------------- artifacts */
function fileUrl(rec, name) {
  const token = encodeURIComponent(client.token);
  const recParam = rec ? `&rec=${encodeURIComponent(rec.id)}` : '';
  return `${client.base}/api/skill/file?name=${encodeURIComponent(name)}${recParam}&t=${token}`;
}

async function fetchJson(rec, name) {
  try {
    const res = await fetch(fileUrl(rec, name));
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  }
}

async function statsHtml(rec) {
  const [s0, pr] = await Promise.all([
    fetchJson(rec, 'stats_stage0.json'),
    fetchJson(rec, 'pipeline_report.json')
  ]);
  return statsHtmlFromSummary({ stage0: s0, pipeline: pr });
}

function statsHtmlFromSummary(summary) {
  const parts = [];
  const s0 = summary?.stage0;
  if (s0?.classes) {
    parts.push('<h4>Stage 0 · 密度分层</h4>');
    parts.push(tableOfDict(s0.classes, ['label', 'volume_mm3', 'pct_of_specimen', 'hu_mean', 'depth_mean_mm']));
    if (s0.meta) {
      parts.push(`<div style="font-size:10.5px;color:var(--muted)">阈值 ${s0.meta.resin_hu_cut} HU · k=${s0.meta.k} · 体素 ${s0.meta.voxel_mm3} mm³</div>`);
    }
  }
  const pr = summary?.pipeline;
  if (pr) {
    parts.push('<h4>Stage 1 · 壳剔除 / 纹理细分</h4>');
    if (pr.A_shell) parts.push(tableOfFlat(pr.A_shell, '表面壳 A_shell'));
    if (pr.B_summary) parts.push(tableOfFlat(pr.B_summary, '汇总 B_summary'));
    if (pr.C_subclasses) parts.push(tableOfDict(pr.C_subclasses, []));
    if (pr.D_qc) parts.push(tableOfFlat(pr.D_qc, '质控 D_qc'));
    parts.push(`<details><summary>原始 JSON</summary><pre style="white-space:pre-wrap;font-size:10px">${escapeText(JSON.stringify(pr, null, 2))}</pre></details>`);
  }
  return parts.join('') || '<div style="color:var(--muted)">还没有统计结果。</div>';
}

function stripCard(rec) {
  const p = rec.params || {};
  const r = rec.result || {};
  return `<h4>${escapeText(rec.label || '面壳剥离')}</h4>
    <table>
      <tr><td>数据</td><td>${escapeText(rec.case_name || '')}</td></tr>
      <tr><td>时间</td><td>${escapeText(rec.time || '')}</td></tr>
      <tr><td>剥离深度</td><td>${p.depth_mm ?? '—'} mm（${p.iterations ?? '—'} 体素）</td></tr>
      <tr><td>Otsu 阈值</td><td>${p.threshold_hu ?? '—'} HU</td></tr>
      <tr><td>去除体积</td><td>${r.shell_volume_mm3 ?? '—'} mm³（${r.removed_fraction ?? '—'}%）</td></tr>
      <tr><td>用时</td><td>${rec.duration_s ?? '—'} s</td></tr>
    </table>
    <div style="color:var(--muted);font-size:10.5px">该方法只修改渲染掩膜，不产生文件产物；如需文件请运行「分工况流水线」。</div>`;
}

function renderFiles(dir, files) {
  const el = q('#sk-files');
  el.innerHTML = (files || []).map((f) => `
    <div class="sk-file">
      <b>${escapeText(f.name)}</b>
      <span style="color:var(--muted);font-size:10px">${escapeText(f.kind)}</span>
      <span class="sz">${fmtBytes(f.size)}</span>
      <button class="sk-btn" data-open="${escapeText(f.name)}">打开</button>
    </div>`).join('') || '<div style="color:var(--muted)">还没有产物。</div>';
  el.querySelectorAll('[data-open]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const name = btn.getAttribute('data-open');
      if (dir) window.fa.openPath?.(`${dir}\\${name}`);
    });
  });
}

/* ------------------------------------------------------------------ helpers */
function tableOfDict(obj, cols) {
  const entries = Object.entries(obj || {});
  if (!entries.length) return '';
  const keys = new Set(cols && cols.length ? cols : Object.keys(entries[0][1] || {}).slice(0, 8));
  const head = ['', ...keys].map((k) => `<th>${escapeText(k)}</th>`).join('');
  const rows = entries.map(([name, row]) => {
    const cells = [...keys].map((k) => {
      const v = row?.[k];
      return `<td>${typeof v === 'number' ? (Math.abs(v) >= 100 ? Math.round(v) : Number(v.toFixed(3))) : escapeText(v ?? '')}</td>`;
    }).join('');
    return `<tr><td>${escapeText(name)}</td>${cells}</tr>`;
  }).join('');
  return `<table>${head}${rows}</table>`;
}

function tableOfFlat(obj, title) {
  const fmt = (v) => {
    if (typeof v === 'number') return escapeText(String(Number(v.toFixed(3))));
    if (v === null || v === undefined) return '';
    if (typeof v === 'object') return `<span style="font-family:var(--mono);font-size:10px">${escapeText(JSON.stringify(v))}</span>`;
    return escapeText(String(v));
  };
  const rows = Object.entries(obj || {})
    .map(([k, v]) => `<tr><td>${escapeText(k)}</td><td>${fmt(v)}</td></tr>`)
    .join('');
  return rows ? `<h4>${escapeText(title)}</h4><table>${rows}</table>` : '';
}

function fmtBytes(n) {
  if (!n) return '—';
  if (n > 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
  if (n > 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${n} B`;
}

function escapeText(text) {
  return String(text ?? '').replace(/[&<>"']/g, (m) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]
  ));
}

let toastTimer = null;
function toast(text) {
  const el = q('#sk-toast');
  q('#sk-toast-text').textContent = text;
  el.classList.add('show');
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove('show'), 2600);
}
