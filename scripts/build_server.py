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
    "--add-data",
    "src/bf_highlight/review/templates;src/bf_highlight/review/templates",
    "--add-data",
    "src/bf_highlight/review/static;src/bf_highlight/review/static",
    "--add-data",
    "scripts/BuildBlockFrontProject.cs;scripts",
    "--add-data",
    "scripts/ValidateVegasMarkers.cs;scripts",
    "scripts/desktop_backend.py",
]
raise SystemExit(subprocess.run(command, env=os.environ.copy()).returncode)
