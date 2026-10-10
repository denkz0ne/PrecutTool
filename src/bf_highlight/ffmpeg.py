from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any


VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".m4v"}


def run_json(args: list[str]) -> dict[str, Any]:
    result = subprocess.run(args, check=True, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return json.loads(result.stdout)


def probe_media(ffprobe: Path, video_path: Path) -> dict[str, Any]:
    return run_json([
        str(ffprobe),
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(video_path),
    ])


def parse_fps(value: str | None) -> float:
    if not value or value == "0/0":
        return 0.0
    if "/" not in value:
        return float(value)
    numerator, denominator = value.split("/", 1)
    den = float(denominator)
    return 0.0 if den == 0 else float(numerator) / den


def iter_videos(source: Path) -> list[Path]:
    from .export_assets import is_managed_export_asset
    if is_managed_export_asset(source):
        return []
    if source.is_file() and source.suffix.lower() in VIDEO_EXTENSIONS:
        return [source]
    return sorted(path for path in source.rglob("*") if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS and not is_managed_export_asset(path))
