"""Build the backend sidecar without inheriting workstation import paths."""
from __future__ import annotations

import os
import subprocess
import sys

os.environ.pop("PYTHONPATH", None)
command = [
    sys.executable,
    "-m",
    "PyInstaller",
    "--clean",
    "--noconfirm",
    "--onedir",
    "--console",
    "--name",
    "PrecutToolServer",
    "--specpath",
    ".",
    "--workpath",
    "build/pyinstaller",
    "--paths",
    "src",
    "--hidden-import",
    "bf_highlight.cli",
    "--collect-all",
    "cv2",
    "--collect-all",
    "rapidocr_onnxruntime",
    "--collect-all",
    "onnxruntime",
    "--collect-all",
    "fastapi",
    "--collect-all",
    "uvicorn",
    "--collect-all",
    "starlette",
    "--collect-submodules",
    "mcp.server",
    "--collect-data",
    "mcp",
    "--collect-all",
    "mcp_types",
    "--collect-data",
    "jsonschema_specifications",
    "--add-data",
    "src/bf_highlight;src/bf_highlight",
    "--add-data",
    "scripts/BuildBlockFrontProject.cs;scripts",
    "--add-data",
    "scripts/ValidateVegasMarkers.cs;scripts",
    "--add-data",
    "scripts/combat_ai_engine.py;scripts",
    "--add-data",
    "scripts/Prepare-CombatAI.ps1;scripts",
    "scripts/desktop_backend.py",
]
raise SystemExit(subprocess.run(command, env=os.environ.copy()).returncode)
