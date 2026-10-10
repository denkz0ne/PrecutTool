from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .ffmpeg import parse_fps, probe_media


def file_hash(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def media_info(ffprobe: Path, video_path: Path) -> dict[str, Any]:
    probe = probe_media(ffprobe, video_path)
    streams = probe.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
    fmt = probe.get("format", {})
    duration = float(video.get("duration") or fmt.get("duration") or 0.0)
    stat = video_path.stat()
    creation_time = str((fmt.get("tags") or {}).get("creation_time") or "").strip()
    recording_time_utc = ""
    if creation_time:
        try:
            timestamp = datetime.fromisoformat(creation_time.replace("Z", "+00:00"))
            if timestamp.tzinfo is not None:
                recording_time_utc = timestamp.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        except ValueError:
            pass
    if not recording_time_utc:
        recording_time_utc = datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat().replace("+00:00", "Z")
    return {
        "path": str(video_path.resolve()),
        "sha256": file_hash(video_path),
        "size_bytes": stat.st_size,
        "duration": duration,
        "fps": parse_fps(video.get("avg_frame_rate") or video.get("r_frame_rate")),
        "width": int(video.get("width") or 0),
        "height": int(video.get("height") or 0),
        "video_codec": str(video.get("codec_name") or ""),
        "audio_codec": str(audio.get("codec_name") or ""),
        "audio_channels": audio.get("channels"),
        "recording_time_utc": recording_time_utc,
        "recording_time_source": "metadata" if creation_time and recording_time_utc else "filesystem",
    }
