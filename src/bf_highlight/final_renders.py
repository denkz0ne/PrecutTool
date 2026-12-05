from __future__ import annotations

import time
import subprocess
import os
from pathlib import Path
from typing import Any

from .config import resolve_project_output
from .ffmpeg import VIDEO_EXTENSIONS, probe_media
from .export_assets import is_managed_export_asset


def _folder_lines(value: str | None) -> list[str]:
    return [line.strip() for line in str(value or "").splitlines() if line.strip()]


def render_search_roots(config, project) -> list[Path]:
    roots = [resolve_project_output(config, project, "render_dirs", value) for value in _folder_lines(project["render_dirs"])]
    vegas_path = (resolve_project_output(config, project, "vegas_project_path", project["vegas_project_path"])
                  if project["vegas_project_path"] else None)
    if vegas_path:
        roots.append(vegas_path if vegas_path.is_dir() else vegas_path.parent)
    result, seen = [], set()
    for root in roots:
        key = str(root.resolve()).casefold()
        if root.exists() and key not in seen:
            seen.add(key)
            result.append(root)
    return result


def scan_final_renders(conn, config: dict[str, Any], project_id: int, *, now: float | None = None, stable_seconds: float | None = None, max_depth: int | None = None) -> dict[str, int]:
    project = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if project is None:
        raise ValueError("Project not found")
    raw_sources = {str(Path(row[0]).resolve()).casefold() for row in conn.execute("SELECT path FROM videos").fetchall()}
    seen_paths: set[str] = set()
    current_time = time.time() if now is None else now
    final_settings = config.get("final_renders", {})
    stable_seconds = float(final_settings.get("stability_seconds", 2.0) if stable_seconds is None else stable_seconds)
    max_depth = int(final_settings.get("max_depth", 2) if max_depth is None else max_depth)
    result = {"seen": 0, "checking": 0, "ready": 0, "failed": 0}
    for root in render_search_roots(config, project):
        matches: list[Path] = []
        for directory, subdirectories, filenames in os.walk(root):
            current = Path(directory)
            if is_managed_export_asset(current):
                subdirectories[:] = []
                continue
            depth = len(current.relative_to(root).parts)
            if depth >= max_depth:
                subdirectories[:] = []
            matches.extend(current / name for name in filenames if Path(name).suffix.lower() in VIDEO_EXTENSIONS)
        for path in sorted(matches):
            resolved = str(path.resolve())
            key = resolved.casefold()
            if key in raw_sources or key in seen_paths:
                continue
            seen_paths.add(key)
            prior = None
            try:
                stat = path.stat()
                prior = conn.execute("SELECT * FROM final_renders WHERE project_id = ? AND path = ?", (project_id, resolved)).fetchone()
                if prior is None:
                    conn.execute(
                        "INSERT INTO final_renders(project_id, path, size_bytes, mtime_ns, state, last_seen_at) VALUES(?, ?, ?, ?, 'checking', ?)",
                        (project_id, resolved, stat.st_size, stat.st_mtime_ns, current_time),
                    )
                    result["checking"] += 1
                    continue
                result["seen"] += 1
                if int(prior["size_bytes"]) != stat.st_size or int(prior["mtime_ns"]) != stat.st_mtime_ns:
                    conn.execute("UPDATE final_renders SET size_bytes=?, mtime_ns=?, state='checking', last_seen_at=? WHERE id=?", (stat.st_size, stat.st_mtime_ns, current_time, prior["id"]))
                    result["checking"] += 1
                    continue
                if prior["state"] in {"confirmed", "rejected"}:
                    continue
                if current_time - float(prior["last_seen_at"]) < stable_seconds:
                    result["checking"] += 1
                    continue
                probe = probe_media(Path(config["paths"]["ffprobe"]), path)
                stream = next((item for item in probe.get("streams", []) if item.get("codec_type") == "video"), None)
                if stream is None:
                    raise ValueError("No video stream")
                duration = float(stream.get("duration") or probe.get("format", {}).get("duration") or 0.0)
                if duration <= 0:
                    raise ValueError("Video duration is unavailable")
                conn.execute(
                    "UPDATE final_renders SET duration=?, width=?, height=?, video_codec=?, state='candidate' WHERE id=?",
                    (duration, int(stream.get("width") or 0), int(stream.get("height") or 0), str(stream.get("codec_name") or ""), prior["id"]),
                )
                result["ready"] += 1
            except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError):
                if prior is not None:
                    conn.execute("UPDATE final_renders SET state='failed' WHERE id=?", (prior["id"],))
                result["failed"] += 1
    conn.commit()
    return result


def list_final_renders(conn, project_id: int) -> list[dict[str, Any]]:
    return [dict(row) for row in conn.execute("SELECT * FROM final_renders WHERE project_id=? ORDER BY mtime_ns DESC, id DESC", (project_id,)).fetchall()]
