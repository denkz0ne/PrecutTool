from __future__ import annotations

import json
import os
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


def iter_videos(source: Path, *, ignore_dirs: set[str] | None = None) -> list[Path]:
    from .export_assets import MARKER, is_managed_export_asset, is_managed_export_directory

    ignored = ignore_dirs or set()
    if any(part.lower() in ignored for part in source.parts) or is_managed_export_asset(source):
        return []
    if source.is_file() and source.suffix.lower() in VIDEO_EXTENSIONS:
        return [source]

    videos: list[Path] = []
    directories = [source]
    while directories:
        directory = directories.pop()
        try:
            with os.scandir(directory) as listing:
                entries = list(listing)
        except OSError:
            continue
        if directory != source and any(entry.name == MARKER for entry in entries) and is_managed_export_directory(directory):
            continue
        for entry in entries:
            try:
                if entry.is_dir(follow_symlinks=False):
                    if entry.name.lower() not in ignored and (os.name != "nt" or not entry.is_junction()):
                        directories.append(Path(entry.path))
                elif Path(entry.name).suffix.lower() in VIDEO_EXTENSIONS and entry.is_file():
                    videos.append(Path(entry.path))
            except OSError:
                continue
    return sorted(videos)
