"""Engine entry point.

Usage
-----
    python -m faceatlas --root <data-root> --cache <cache-dir> --port 0

The process prints one line ``FA_READY {json}`` on stdout as soon as the HTTP
API is listening; the Electron main process reads it to learn the port/token.

Self test (headless, no UI):
    python -m faceatlas --selftest --out out_dir [--case <name substring>]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback

from .session import Session
from .server import ApiServer


def default_root() -> str:
    env = os.environ.get("FA_DATA_ROOT")
    if env and os.path.isdir(env):
        return env
    return os.getcwd()


def default_cache() -> str:
    env = os.environ.get("FA_CACHE_DIR")
    if env:
        return env
    here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(here, "cache")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="faceatlas", description="Face-Atlas microCT engine")
    ap.add_argument("--root", default=default_root(), help="DICOM data root")
    ap.add_argument("--cache", default=default_cache(), help="cache directory")
    ap.add_argument("--logs", default="", help="log directory (defaults to <cache>/../logs)")
    ap.add_argument("--mcp-stdio", action="store_true",
                    help="run the MCP stdio bridge against a running engine and exit")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--token", default=None)
    ap.add_argument("--max-dim", type=int, default=1400, help="max display-grid edge")
    ap.add_argument("--vr-dim", type=int, default=640, help="max VR-grid edge")
    ap.add_argument("--mem-budget-gb", type=float, default=12.0, help="hard RAM budget (GB)")
    ap.add_argument("--selftest", action="store_true", help="render a few frames and exit")
    ap.add_argument("--case", default="", help="case name substring for --selftest")
    ap.add_argument("--out", default="", help="output dir for --selftest")
    ap.add_argument("--quiet", action="store_true")
    return ap


def run_mcp_stdio() -> int:
    """Run the stdio to HTTP bridge for packaged builds."""
    from . import mcp_stdio
    return mcp_stdio.main()


def selftest(args) -> int:
    out = args.out or os.path.join(os.getcwd(), "_selftest")
    os.makedirs(out, exist_ok=True)
    session = Session(args.root, args.cache, args.max_dim, args.vr_dim)
    t0 = time.time()
    print(f"[selftest] scanning {args.root} …", flush=True)
    session.scan_cases()
    if not session.cases:
        print("[selftest] no cases found", flush=True)
        return 2
    info = None
    if args.case:
        info = next((c for c in session.cases if args.case.lower() in (c.name + c.path).lower()), None)
    info = info or session.cases[0]
    print(f"[selftest] loading {info.name} ({info.files} files, {info.dims}) …", flush=True)
    session._load_case(info)
    print(f"[selftest] loaded in {time.time() - t0:.1f}s", flush=True)
    if session.vol is None:
        return 3

    t0 = time.time()
    vr, _ = session.frame("vr", 900, 700, 92)
    open(os.path.join(out, "vr.jpg"), "wb").write(vr)
    print(f"[selftest] vr frame {len(vr)} bytes in {time.time() - t0:.2f}s", flush=True)

    for pane in ("axial", "coronal", "sagittal"):
        t0 = time.time()
        data, _ = session.frame(pane, 720, 720, 92)
        open(os.path.join(out, f"{pane}.jpg"), "wb").write(data)
        print(f"[selftest] {pane} {len(data)} bytes in {(time.time() - t0) * 1000:.0f}ms", flush=True)

    # exercise the editing tools
    t0 = time.time()
    w, h = 900, 700
    pts = [[w * 0.3, h * 0.2], [w * 0.7, h * 0.2], [w * 0.7, h * 0.8], [w * 0.3, h * 0.8]]
    session.op_vr_cut(points=pts, ref_w=w, ref_h=h, mode="inside")
    waited = 0.0
    while session.busy.get("active") and waited < 120:
        time.sleep(0.2)
        waited += 0.2
    print(f"[selftest] cut applied in {time.time() - t0:.1f}s (ops={len(session.ops.ops)})", flush=True)
    vr, _ = session.frame("vr", 900, 700, 92)
    open(os.path.join(out, "vr_cut.jpg"), "wb").write(vr)

    session.op_vr_undo()
    waited = 0.0
    while session.busy.get("active") and waited < 120:
        time.sleep(0.2)
        waited += 0.2
    vr, _ = session.frame("vr", 900, 700, 92)
    open(os.path.join(out, "vr_undo.jpg"), "wb").write(vr)
    print(f"[selftest] undo done (ops={len(session.ops.ops)})", flush=True)

    state = session.state()
    with open(os.path.join(out, "state.json"), "w", encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False, indent=2)
    print(f"[selftest] wrote {out}", flush=True)
    session.shutdown()
    return 0


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.mcp_stdio:
        return run_mcp_stdio()
    if args.selftest:
        try:
            return selftest(args)
        except Exception:                                       # noqa: BLE001
            traceback.print_exc()
            return 1

    session = Session(args.root, args.cache, args.max_dim, args.vr_dim,
                      mem_budget_gb=args.mem_budget_gb)
    if args.logs:
        os.makedirs(args.logs, exist_ok=True)
        session.logs_dir = args.logs
    server = ApiServer(session, args.host, args.port, args.token)
    server.start()
    payload = {"port": server.port, "token": server.token, "pid": os.getpid(), "root": session.root}
    print("FA_READY " + json.dumps(payload), flush=True)
    if not args.quiet:
        print(f"[faceatlas] listening on http://{args.host}:{server.port}", flush=True)
    session.scan_cases(background=True)
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
        session.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
