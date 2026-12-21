/* Sample list sidebar. */

import { fmtBytes } from './util.js';

export class Sidebar {
  constructor(app) {
    this.app = app;
    this.list = document.querySelector('#sample-list');
    this.countEl = document.querySelector('#side-count');
    this.rootEl = document.querySelector('#root-path');
    this.searchEl = document.querySelector('#inp-search');
    this.filter = '';
    this.signature = '';

    this.searchEl.addEventListener('input', () => {
      this.filter = (this.searchEl.value || '').trim().toLowerCase();
      this.signature = '';
      this.render(this.app.state);
    });

    this.list.addEventListener('click', (ev) => {
      const row = ev.target.closest('.sample');
      if (!row) return;
      const id = row.dataset.id;
      if (id && id !== this.app.stateId()) this.app.openCase(id);
    });
  }

  update(state) {
    if (!state) return;
    this.rootEl.textContent = state.root || '—';
    this.rootEl.title = state.root || '';
    this.render(state);
  }

  render(state) {
    if (!state) return;
    const cases = state.cases || [];
    const active = state.case?.id || '';
    const loadingId = state.busy?.active && state.busy.kind === 'load' ? (this.app.pendingCase || '') : '';
    const shown = cases.filter((c) => !this.filter || `${c.name} ${c.series} ${c.patient}`.toLowerCase().includes(this.filter));

    this.countEl.textContent = this.filter
      ? `${shown.length} / ${cases.length} 个样本`
      : `${cases.length} 个样本`;

    const sig = JSON.stringify([cases.map((c) => [c.id, c.name, c.files, c.dims, c.error, c.kind]),
      active, loadingId, this.filter]);
    if (sig === this.signature) return;
    this.signature = sig;

    if (!shown.length) {
      this.list.innerHTML = `<div class="side-empty">${cases.length ? '没有匹配的样本' : '未发现 DICOM 序列'}</div>`;
      return;
    }

    const frag = document.createDocumentFragment();
    for (const c of shown) {
      const row = document.createElement('div');
      row.className = 'sample';
      if (c.id === active) row.classList.add('active');
      if (c.id === loadingId) row.classList.add('loading');
      row.dataset.id = c.id;
      const [nz, ny, nx] = c.dims || [0, 0, 0];
      const isVg = c.kind === 'vg';
      const isImage = c.kind === 'image';
      if (isVg) row.classList.add('is-vg');
      if (isImage) row.classList.add('is-image');
      const meta = isVg
        ? `${escapeHtml(c.note || 'VG 工程')} · ${fmtBytes(c.bytes_total)}<br><span class="vg-hint">点开自动转 DICOM 并加载</span>`
        : isImage
          ? `${ny}×${nx} · ${fmtBytes(c.bytes_total)}<br>${escapeHtml(c.series || c.patient || '二维图像')}`
          : `${nz} 层 · ${ny}×${nx} · ${fmtBytes(c.bytes_total)}<br>${escapeHtml(c.series || c.patient || '')}`;
      const chip = isVg ? '<span class="vg-chip">VG</span>'
        : isImage ? '<span class="vg-chip">2D</span>' : '';
      row.innerHTML = `
        <img class="thumb" alt="" loading="lazy" />
        <div class="s-main">
          <div class="s-name" title="${escapeHtml(c.name)}">${escapeHtml(c.name)}${chip}</div>
          <div class="s-meta">${meta}</div>
        </div>
        <div class="s-badge"></div>`;
      const thumb = row.querySelector('.thumb');
      if (isVg) {
        thumb.remove();
        const mark = document.createElement('div');
        mark.className = 'vg-mark';
        mark.textContent = 'V';
        row.insertBefore(mark, row.firstChild);
      } else {
        thumb.src = this.app.client.thumbUrl(c.id);
        thumb.addEventListener('error', () => { thumb.style.visibility = 'hidden'; }, { once: true });
      }
      frag.appendChild(row);
    }
    this.list.replaceChildren(frag);
  }
}

function escapeHtml(text) {
  return String(text ?? '').replace(/[&<>"']/g, (m) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]
  ));
}
