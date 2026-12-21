"""Append-only processing history (which sample was processed, how, when).

Every *processing* action the app performs is recorded here so the skill window
can list it and jump back to a past result:

    method = "shell_strip"   face-atlas Stage 1a surface-shell removal (view only)
    method = "pipeline"      stage0 + stage1 + HTML report (file artifacts)

Storage: ``<cache_root>/history.jsonl`` (one JSON object per line, newest last).
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional

MAX_RECORDS = 800


class HistoryStore:
    def __init__(self, cache_root: str) -> None:
        self.path = Path(cache_root) / "history.jsonl"
        self.lock = threading.RLock()
        self._cache: Optional[List[Dict]] = None

    # ------------------------------------------------------------------ read
    def _load(self) -> List[Dict]:
        if self._cache is not None:
            return self._cache
        records: List[Dict] = []
        if self.path.is_file():
            try:
                with self.path.open("r", encoding="utf-8") as fh:
                    for line in fh:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            records.append(json.loads(line))
                        except Exception:                   # noqa: BLE001
                            continue
            except OSError:
                records = []
        self._cache = records
        return records

    def list(self, limit: int = 200, compact: bool = True) -> List[Dict]:
        with self.lock:
            out: List[Dict] = []
            for item in reversed(self._load()[-limit:]):
                rec = dict(item)
                if compact:
                    rec['file_count'] = len(rec.get('files') or [])
                    rec.pop('files', None)
                out.append(rec)
            return out

    def get(self, record_id: str) -> Optional[Dict]:
        with self.lock:
            for rec in reversed(self._load()):
                if rec.get("id") == record_id:
                    return dict(rec)
        return None

    # ----------------------------------------------------------------- write
    def append(self, record: Dict) -> Dict:
        with self.lock:
            records = self._load()
            rec = dict(record)
            rec.setdefault("ts", time.time())
            rec.setdefault("time", time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(rec["ts"])))
            rec["id"] = f"r{int(rec['ts'] * 1000)}_{len(records) % 100000:05d}"
            records.append(rec)
            trim = records[-MAX_RECORDS:]
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("w", encoding="utf-8") as fh:
                    for item in trim:
                        fh.write(json.dumps(item, ensure_ascii=False) + "\n")
            except OSError:
                pass
            self._cache = trim
            return dict(rec)
