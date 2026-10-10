from __future__ import annotations

import hashlib
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .ffmpeg import parse_fps, probe_media


NVIDIA_DVR_FILENAME = re.compile(
    r"^.+ (?P<date>\d{4}\.\d{2}\.\d{2}) - "
    r"(?P<hour>\d{2})\.(?P<minute>\d{2})\.(?P<second>\d{2})\.(?P<centisecond>\d{2})\.DVR$",
    re.IGNORECASE,
)


def file_hash(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def filename_recording_time(video_path: Path) -> str | None:
    """Parse NVIDIA Instant Replay filenames whose date/time are local capture time."""
    match = NVIDIA_DVR_FILENAME.fullmatch(video_path.stem)
    if not match:
        return None
    try:
        local_time = datetime.strptime(match["date"], "%Y.%m.%d").replace(
            hour=int(match["hour"]),
            minute=int(match["minute"]),
            second=int(match["second"]),
            microsecond=int(match["centisecond"]) * 10_000,
        ).astimezone()
    except ValueError:
        return None
    return local_time.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def recording_time_info(ffprobe: Path, video_path: Path, probe: dict[str, Any] | None = None) -> tuple[str, str]:
    """Return the capture-end timestamp and its trust source for an existing file."""
    probe = probe if probe is not None else probe_media(ffprobe, video_path)
    fmt = probe.get("format", {})
    creation_time = str((fmt.get("tags") or {}).get("creation_time") or "").strip()
    if not creation_time:
        for stream in probe.get("streams", []):
            creation_time = str((stream.get("tags") or {}).get("creation_time") or "").strip()
            if creation_time:
                break
    if creation_time:
        try:
            timestamp = datetime.fromisoformat(creation_time.replace("Z", "+00:00"))
            if timestamp.tzinfo is not None:
                return timestamp.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"), "metadata"
        except ValueError:
            pass
    filename_time = filename_recording_time(video_path)
    if filename_time:
        return filename_time, "filename"
    return datetime.fromtimestamp(video_path.stat().st_mtime, timezone.utc).isoformat().replace("+00:00", "Z"), "filesystem"


def backfill_recording_times(conn, ffprobe: Path) -> int:
    """Populate missing video timestamps without replacing any existing timestamp."""
    rows = conn.execute(
        "SELECT id, path, recording_time_utc, recording_time_source FROM videos "
        "WHERE recording_time_utc = '' OR recording_time_utc IS NULL "
        "OR recording_time_source IN ('unknown', 'filesystem')"
    ).fetchall()
    updated = 0
    for row in rows:
        video_path = Path(str(row["path"]))
        if not video_path.is_file():
            continue
        current_source = str(row["recording_time_source"] or "unknown")
        filename_time = filename_recording_time(video_path) if current_source == "filesystem" else None
        if filename_time:
            timestamp, source = filename_time, "filename"
        elif row["recording_time_utc"]:
            continue
        else:
            try:
                timestamp, source = recording_time_info(ffprobe, video_path)
            except (OSError, ValueError, TypeError, subprocess.SubprocessError):
                continue
        conn.execute(
            "UPDATE videos SET recording_time_utc = ?, recording_time_source = ? WHERE id = ?",
            (timestamp, source, row["id"]),
        )
        updated += 1
    return updated


def media_info(ffprobe: Path, video_path: Path) -> dict[str, Any]:
    probe = probe_media(ffprobe, video_path)
    streams = probe.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
    fmt = probe.get("format", {})
    duration = float(video.get("duration") or fmt.get("duration") or 0.0)
    stat = video_path.stat()
    recording_time_utc, recording_time_source = recording_time_info(ffprobe, video_path, probe)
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
        "recording_time_source": recording_time_source,
    }
