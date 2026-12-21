"""Frozen entry point for the Face-Atlas engine.

The PyInstaller build bundles this file plus the ``faceatlas`` package; the
resulting executable behaves exactly like ``python -m faceatlas``:

    faceatlas --root <data> --cache <cache> --logs <logs> --port 0 --quiet
    faceatlas --mcp-stdio          # stdio ⇄ HTTP MCP bridge
    faceatlas --selftest           # headless smoke test
"""

import sys

from faceatlas.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
