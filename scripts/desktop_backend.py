"""PyInstaller entry point for the Electron-managed local backend."""
from __future__ import annotations

import sys
from pathlib import Path

bundle_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(bundle_root / "src"))

from bf_highlight.cli import main


if __name__ == "__main__":
    raise SystemExit(main())
