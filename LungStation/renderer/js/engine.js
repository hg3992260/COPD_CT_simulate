/* Thin HTTP client for the local Python/VTK engine. */

export class EngineClient {
  constructor(info) {
    this.base = `http://127.0.0.1:${info.port}`;
    this.token = info.token;
    this.info = info;
    this._es = null;
  }

  async call(op, args = {}) {
    const res = await fetch(`${this.base}/api/call?t=${encodeURIComponent(this.token)}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ op, args })
    });
    if (!res.ok) throw new Error(`engine HTTP ${res.status}`);
    const json = await res.json();
    if (!json.ok) throw new Error(json.error || `${op} failed`);
    return json.result;
  }

  async state() {
    const res = await fetch(`${this.base}/api/state?t=${encodeURIComponent(this.token)}`, { cache: 'no-store' });
    if (!res.ok) throw new Error(`engine HTTP ${res.status}`);
    const json = await res.json();
    if (!json.ok) throw new Error(json.error || 'state failed');
    return json.state;
  }

  frameUrl(pane, w, h, rev = 0) {
    const q = new URLSearchParams({
      pane, w: String(Math.round(w)), h: String(Math.round(h)),
      q: '90', rev: String(rev), t: this.token
    });
    return `${this.base}/api/frame?${q.toString()}`;
  }

  thumbUrl(id) {
    return `${this.base}/api/thumb?id=${encodeURIComponent(id)}&t=${encodeURIComponent(this.token)}`;
  }

  connect(onEvent) {
    if (this._es) this._es.close();
    const es = new EventSource(`${this.base}/api/events?t=${encodeURIComponent(this.token)}`);
    es.onmessage = (evt) => {
      try { onEvent(JSON.parse(evt.data)); } catch { /* ignore malformed */ }
    };
    es.onerror = () => { /* EventSource retries by itself */ };
    this._es = es;
    return es;
  }
}
