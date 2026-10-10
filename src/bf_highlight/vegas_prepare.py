from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any
from uuid import uuid4

from .ffmpeg import probe_media


def _clip_name(index: int) -> str:
    return f"clip_{index:04d}.mp4"


def _select_h264_encoder(available: set[str]) -> tuple[str, list[str]]:
    if "libx264" in available:
        return "libx264", ["-preset", "veryfast", "-crf", "18", "-profile:v", "high"]
    if "h264_mf" in available:
        return "h264_mf", ["-b:v", "12M"]
    raise RuntimeError("VEGAS clip preparation requires an H.264 encoder (libx264 or h264_mf).")


def _available_video_encoders(ffmpeg: Path) -> set[str]:
    result = subprocess.run(
        [str(ffmpeg), "-hide_banner", "-encoders"],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    encoders = set()
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) >= 2 and re.fullmatch(r"[VASD.]{6}", fields[0]):
            encoders.add(fields[1])
    return encoders


def prepare_vegas_media(ffmpeg: Path, json_path: Path, output_dir: Path) -> Path:
    payload: dict[str, Any] = json.loads(json_path.read_text(encoding="utf-8"))
    output_dir = output_dir.resolve() / uuid4().hex
    output_dir.mkdir(parents=True, exist_ok=False)
    prepared = {"project": payload.get("project") or {}, "clips": []}
    timeline = 0.0
    clips = payload.get("clips") or []
    encoder, encoder_options = _select_h264_encoder(_available_video_encoders(ffmpeg)) if clips else ("", [])
    for index, clip in enumerate(clips, 1):
        source = Path(str(clip["source"]))
        source_in = float(clip["source_in"])
        duration = max(0.0, float(clip["source_out"]) - source_in)
        playback_rate = float(clip.get("playback_rate") or 1.0)
        timeline_duration = duration / playback_rate if playback_rate > 0 else duration
        target = output_dir / _clip_name(index)
        if duration <= 0:
            continue
        info = probe_media(ffmpeg.with_name("ffprobe" + ffmpeg.suffix), source)
        command = [
            str(ffmpeg),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{source_in:.6f}",
            "-i",
            str(source),
            "-t",
            f"{duration:.6f}",
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-c:v",
            encoder,
            *encoder_options,
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(target),
        ]
        try:
            subprocess.run(command, check=True, capture_output=True, text=True, encoding="utf-8", errors="replace")
            if not target.exists() or not target.stat().st_size:
                raise RuntimeError(f"No video was produced for {source.name}")
        except Exception:
            target.unlink(missing_ok=True)
            raise
        new_clip = dict(clip)
        new_clip["source"] = str(target)
        new_clip["source_in"] = 0.0
        new_clip["source_out"] = round(duration, 6)
        new_clip["timeline_start"] = round(timeline, 3)
        new_clip["timeline_end"] = round(timeline + timeline_duration, 3)
        new_clip["source_width"] = int(clip.get("source_width") or 1920)
        new_clip["source_height"] = int(clip.get("source_height") or 1080)
        new_clip["source_fps"] = float(clip.get("source_fps") or payload.get("project", {}).get("fps") or 60.0)
        prepared["clips"].append(new_clip)
        timeline += timeline_duration
    prepared_path = output_dir / "prepared.json"
    prepared_path.write_text(json.dumps(prepared, ensure_ascii=False, indent=2), encoding="utf-8")
    return prepared_path
