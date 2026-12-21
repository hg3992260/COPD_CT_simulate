"""stdio ⇄ HTTP bridge for the face-atlas MCP endpoint.

Some MCP clients only speak stdio.  This module reads the engine's discovery
file (``logs/mcp.json``) and proxies newline-delimited JSON-RPC to
``POST /mcp`` so such a client works without extra configuration:

    mcpServers: { "face-atlas": { "command": "python",
                                  "args": ["-m", "faceatlas.mcp_stdio"] } }
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))          # .../face-atlas


def _discovery_path() -> str:
    """Locate the engine's discovery file (works in dev and frozen builds)."""
    env = os.environ.get("FA_MCP_DISCOVERY")
    if env:
        return env
    app_root = os.environ.get("FA_APP_ROOT")            # set by the Electron main process
    if app_root:
        return os.path.join(app_root, "logs", "mcp.json")
    return os.path.join(ROOT, "logs", "mcp.json")


DISCOVERY = _discovery_path()


def _load_endpoint() -> str:
    with open(DISCOVERY, "r", encoding="utf-8") as fh:
        return json.load(fh)["endpoint"]


def _post(endpoint: str, payload: dict) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(endpoint, data=data, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as res:
            return json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:               # noqa: PERF203
        return {"jsonrpc": "2.0", "id": payload.get("id"),
                "error": {"code": -32000, "message": f"HTTP {exc.code}"}}
    except Exception as exc:                            # noqa: BLE001
        return {"jsonrpc": "2.0", "id": payload.get("id"),
                "error": {"code": -32000, "message": str(exc)}}


def main() -> int:
    endpoint = _load_endpoint()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except Exception:                               # noqa: BLE001
            continue
        reply = _post(endpoint, payload)
        if reply is not None:
            sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
