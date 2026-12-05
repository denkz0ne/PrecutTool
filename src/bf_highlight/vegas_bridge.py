from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from .export import include_vegas_event_marker


def find_vegas_executable() -> str | None:
    for name in ("vegas210.exe", "vegas230.exe", "vegas220.exe", "vegas200.exe", "vegas190.exe", "vegas180.exe", "vegas170.exe"):
        found = shutil.which(name)
        if found:
            return found
    candidates = [
        Path(r"C:\Program Files\VEGAS\VEGAS Pro 21.0\vegas210.exe"),
        Path(r"C:\Program Files\VEGAS\VEGAS Pro 23.0\vegas230.exe"),
        Path(r"C:\Program Files\VEGAS\VEGAS Pro 22.0\vegas220.exe"),
        Path(r"C:\Program Files\VEGAS\VEGAS Pro 20.0\vegas200.exe"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def safe_project_filename(name: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "_", name.strip())
    return value.strip("._-") or "Vegas_Project"


def default_veg_output_path(root: Path, project_name: str, export_dir: str) -> Path:
    folder = Path(export_dir) if export_dir else Path("exports")
    if not folder.is_absolute():
        folder = root / folder
    return folder / f"{safe_project_filename(project_name)}.veg"


def _b64(value: object) -> str:
    return base64.b64encode(str(value or "").encode("utf-8")).decode("ascii")


def write_vegas_manifest(json_path: Path) -> Path:
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    project = payload.get("project") or {}
    manifest_path = json_path.with_suffix(".vegas_manifest.tsv")
    rows = [
        "\t".join([
            "PROJECT",
            str(int(project.get("width") or 1080)),
            str(int(project.get("height") or 1920)),
            str(float(project.get("fps") or 60.0)),
            _b64(project.get("layout") or "vertical_blur_square"),
        ])
    ]
    for clip_index, clip in enumerate(payload.get("clips") or []):
        rows.append("\t".join([
            "CLIP",
            _b64(clip.get("source")),
            str(float(clip.get("source_in") or 0.0)),
            str(float(clip.get("source_out") or 0.0)),
            str(float(clip.get("timeline_start") or 0.0)),
            str(float(clip.get("timeline_end") or 0.0)),
            _b64(clip.get("category") or "HIGHLIGHT"),
            _b64(clip.get("status") or ""),
            _b64(clip.get("tags") or ""),
            _b64(clip.get("notes") or ""),
            str(int(clip.get("source_width") or 0)),
            str(int(clip.get("source_height") or 0)),
            str(float(clip.get("source_fps") or 0.0)),
            str(int(clip.get("audio_channels") or 0)),
            _b64(clip.get("layout") or project.get("layout") or "vertical_blur_square"),
            str(float(clip.get("playback_rate") or 1.0)),
            "1" if clip.get("mute_slow_motion_audio") else "0",
        ]))
        assembly = project.get("layout") == "assembly"
        if assembly:
            for layer in clip["layers"]:
                coordinates = [
                    str(float(layer[rectangle][field]))
                    for rectangle in ("source", "destination")
                    for field in ("x", "y", "width", "height")
                ]
                slot = [str(int(layer["track_slot"]))] if "track_slot" in layer else []
                rows.append("\t".join([
                    "LAYER", str(clip_index), _b64(layer["name"]), str(float(layer["opacity"])),
                    "1" if layer.get("blur") else "0", *coordinates, *slot,
                ]))
        for marker in clip.get("event_markers") or []:
            if not assembly and not include_vegas_event_marker(marker):
                continue
            fields = [
                "MARKER",
                str(clip_index),
                str(float(marker.get("timeline_time") or 0.0)),
                str(float(marker.get("source_time") or 0.0)),
                _b64(marker.get("type") or "event"),
                str(float(marker.get("confidence") or 0.0)),
            ]
            if marker.get("label"):
                fields.append(_b64(marker["label"]))
            rows.append("\t".join(fields))
    manifest_path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return manifest_path


def launch_vegas_bridge(json_path: Path, output_path: Path, script_path: Path, *, wait: bool = False, executable: str | None = None) -> list[str]:
    vegas = executable or find_vegas_executable()
    if executable and (not Path(executable).is_file() or Path(executable).suffix.lower() != '.exe'):
        raise RuntimeError('Configured VEGAS executable is missing or invalid')
    if not vegas:
        raise FileNotFoundError("VEGAS Pro executable was not found.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path = write_vegas_manifest(json_path)
    command = [
        vegas,
        "-SCRIPT",
        str(script_path),
    ]
    env = os.environ.copy()
    env["BF_VEGAS_MANIFEST"] = str(manifest_path)
    env["BF_VEGAS_OUTPUT"] = str(output_path)
    result_path = manifest_path.with_suffix(".result.txt")
    result_path.unlink(missing_ok=True)
    env["BF_VEGAS_RESULT"] = str(result_path)
    process = subprocess.Popen(command, env=env)
    if wait:
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            if result_path.exists():
                result = result_path.read_text(encoding="utf-8-sig")
                if result == "OK" and output_path.exists() and output_path.stat().st_size:
                    return command
                if result.startswith("ERROR"):
                    raise RuntimeError("VEGAS could not build the project: " + result[6:])
            if process.poll() is not None:
                raise RuntimeError("VEGAS exited before confirming that the project was saved.")
            time.sleep(0.25)
        raise RuntimeError("VEGAS did not confirm saving within 3 minutes. Check its window for a dialog before retrying.")
    return command
