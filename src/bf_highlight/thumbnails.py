"""Small cached source previews; original media is always opened read-only."""
from __future__ import annotations

import hashlib
import os
import subprocess
import threading
from pathlib import Path
from uuid import uuid4

_thumbnail_workers = threading.BoundedSemaphore(2)


def source_thumbnail(video: dict, seconds: float, ffmpeg: str, cache_dir: Path) -> Path:
    source = Path(video["path"])
    if not source.is_file():
        raise FileNotFoundError("Source video is missing. Relink it to show previews.")
    duration = max(0.0, float(video["duration"]))
    stamp = min(max(0.0, seconds), max(0.0, duration - 0.05))
    key = hashlib.sha256(f"{video['sha256']}:{video['size_bytes']}:{stamp:.3f}:240".encode()).hexdigest()
    cache_dir.mkdir(parents=True, exist_ok=True)
    destination = cache_dir / f"{key}.jpg"
    if destination.is_file():
        return destination
    with _thumbnail_workers:
        if destination.is_file():
            return destination
        temporary = cache_dir / f"{key}-{uuid4().hex}.jpg"
        try:
            subprocess.run([
                ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-ss", f"{stamp:.3f}",
                "-i", str(source), "-frames:v", "1", "-vf", "scale=240:-2", "-an", "-q:v", "4", "-y", str(temporary),
            ], check=True, capture_output=True, timeout=12, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            if not temporary.is_file() or temporary.stat().st_size == 0:
                raise ValueError("A preview frame could not be decoded.")
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)
    return destination
