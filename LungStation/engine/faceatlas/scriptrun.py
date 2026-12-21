"""Run a bundled helper script, with or without a real Python interpreter.

Dev runs shell out to ``sys.executable`` (streaming stdout, killable).  A frozen
(PyInstaller) build has no interpreter, so the script is executed in-process
with ``runpy`` and ``sys.argv`` patched — same output, same exit code, no extra
runtime to ship.
"""

from __future__ import annotations

import contextlib
import os
import runpy
import subprocess
import sys
from typing import Callable, Dict, Optional

LineFn = Optional[Callable[[str], None]]


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


class _LineWriter:
    def __init__(self, cb: LineFn) -> None:
        self.cb = cb
        self.buf = ""

    def write(self, text: str) -> int:
        if not text:
            return 0
        self.buf += text
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            if self.cb and line.strip():
                self.cb(line)
        return len(text)

    def flush(self) -> None:
        if self.buf and self.cb:
            self.cb(self.buf)
        self.buf = ""


def run(script, args, cwd: Optional[str] = None,
        env_extra: Optional[Dict[str, str]] = None,
        on_line: LineFn = None) -> int:
    """Execute ``script args...`` and return its exit code."""
    script = str(script)
    if is_frozen():
        return _run_inproc(script, args, cwd, env_extra, on_line)

    cmd = [sys.executable, script, *args]
    env = dict(os.environ)
    env.update({k: str(v) for k, v in (env_extra or {}).items()})
    proc = subprocess.Popen(
        cmd, cwd=cwd or os.path.dirname(script), env=env, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    for raw in proc.stdout:                                   # type: ignore[union-attr]
        line = raw.rstrip("\n")
        if on_line and line.strip():
            on_line(line)
    return proc.wait()


def _run_inproc(script: str, args, cwd: Optional[str],
                env_extra: Optional[Dict[str, str]], on_line: LineFn) -> int:
    old_argv = sys.argv[:]
    old_cwd = os.getcwd()
    old_path = sys.path[:]
    saved_env = {k: os.environ.get(k) for k in (env_extra or {})}
    writer = _LineWriter(on_line)
    try:
        sys.argv = [script, *[str(a) for a in args]]
        sys.path.insert(0, os.path.dirname(script))
        if cwd:
            os.chdir(cwd)
        for key, value in (env_extra or {}).items():
            os.environ[key] = str(value)
        with contextlib.redirect_stdout(writer), contextlib.redirect_stderr(writer):
            runpy.run_path(script, run_name="__main__")
        return 0
    except SystemExit as exc:
        code = exc.code
        return int(code) if isinstance(code, int) else (0 if code is None else 1)
    finally:
        writer.flush()
        sys.argv = old_argv
        sys.path[:] = old_path
        try:
            os.chdir(old_cwd)
        except OSError:
            pass
        for key, value in saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
