from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from threading import Lock
from typing import Any


VEGAS_CROSSFADE_SECONDS = 1.0
_master_export_lock = Lock()


def include_vegas_event_marker(marker: dict[str, Any]) -> bool:
    """VEGAS occurrence markers are filtered by base type, never display label."""
    marker_type = str(marker.get('type', marker.get('event_type', 'event')))
    return marker_type.casefold() not in {'kill', 'death'}


def export_master(conn: sqlite3.Connection, output_path: Path) -> None:
    with _master_export_lock:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        videos = conn.execute("SELECT * FROM videos ORDER BY path").fetchall()
        payload: dict[str, Any] = {"sources": []}
        for video in videos:
            highlights = conn.execute(
                "SELECT * FROM highlights WHERE video_id = ? ORDER BY start",
                (video["id"],),
            ).fetchall()
            payload["sources"].append({
                "id": video["id"],
                "source": video["path"],
                "duration": video["duration"],
                "fps": video["fps"],
                "resolution": [video["width"], video["height"]],
                "video_codec": video["video_codec"],
                "audio_codec": video["audio_codec"],
                "highlights": [
                    {
                        "id": h["id"],
                        "start": h["start"],
                        "end": h["end"],
                        "category": h["category"],
                        "status": h["status"],
                        "tags": h["tags"],
                        "notes": h["notes"],
                        "confidence": h["confidence"],
                        "approved": None if h["approved"] is None else bool(h["approved"]),
                        "kills": json.loads(h["kills_json"]),
                    }
                    for h in highlights
                ],
            })
        output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def export_vegas(
    conn: sqlite3.Connection,
    output_path: Path,
    project_id: int | None = None,
    highlight_ids: list[int] | None = None,
    project_settings: dict[str, Any] | None = None,
) -> int:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    project_filter = "AND v.project_id = ?" if project_id is not None else ""
    explicit_ids = sorted({int(highlight_id) for highlight_id in highlight_ids or [] if int(highlight_id) > 0})
    if highlight_ids is None:
        selection_filter = "h.status = 'selected' AND v.review_status = 'done'"
        params: tuple[int, ...] = (project_id,) if project_id is not None else ()
    elif explicit_ids:
        selection_filter = f"h.id IN ({', '.join('?' for _ in explicit_ids)})"
        params = (*explicit_ids, *((project_id,) if project_id is not None else ()))
    else:
        selection_filter = "1 = 0"
        params = (project_id,) if project_id is not None else ()
    rows = conn.execute(
        f"""
        SELECT h.*, v.path, v.fps, v.width, v.height, v.audio_channels
        FROM highlights h
        JOIN videos v ON v.id = h.video_id
        WHERE {selection_filter}
          {project_filter}
        ORDER BY v.path, h.start
        """,
        params,
    ).fetchall()
    timeline = 0.0
    clips = []
    project_settings = project_settings or {}
    project_payload = {
        "width": int(project_settings.get("vegas_width", 1080)),
        "height": int(project_settings.get("vegas_height", 1920)),
        "fps": float(project_settings.get("vegas_fps", 60.0)),
        "layout": "vertical_blur_square",
    }
    for row in rows:
        source_duration = float(row["end"]) - float(row["start"])
        slow_motion = bool(project_settings.get("slow_motion_high_fps", True)) and float(row["fps"] or 0.0) > project_payload["fps"]
        playback_rate = project_payload["fps"] / float(row["fps"]) if slow_motion else 1.0
        duration = source_duration / playback_rate
        timeline_start = round(timeline, 3)
        markers = []
        for marker in json.loads(row["kills_json"]):
            if not include_vegas_event_marker(marker):
                continue
            source_time = float(marker.get("time", marker.get("timestamp", 0.0)))
            markers.append({
                "source_time": source_time,
                "timeline_time": round(timeline_start + (source_time - float(row["start"])) / playback_rate, 6),
                "type": str(marker.get("type", marker.get("event_type", "event"))),
                "confidence": float(marker.get("confidence", 0.0)),
            })
            marker_type = str(marker.get("type", marker.get("event_type", "event")))
            if marker_type in project_settings.get("marker_labels", {}):
                markers[-1]["label"] = project_settings["marker_labels"][marker_type]
        clips.append({
            "source": row["path"],
            "source_in": float(row["start"]),
            "source_out": float(row["end"]),
            "timeline_start": timeline_start,
            "timeline_end": round(timeline + duration, 3),
            "category": row["category"] if row["category"] else "HIGHLIGHT",
            "status": row["status"],
            "tags": row["tags"],
            "notes": row["notes"],
            "confidence": row["confidence"],
            "source_width": int(row["width"]),
            "source_height": int(row["height"]),
            "source_fps": float(row["fps"]),
            "playback_rate": playback_rate,
            "mute_slow_motion_audio": slow_motion,
            "audio_channels": row["audio_channels"],
            "layout": project_payload["layout"],
            "kills": json.loads(row["kills_json"]),
            "event_markers": markers,
        })
        # Overlap adjacent clips so VEGAS creates a one-second crossfade on
        # the linked foreground, background, and audio tracks.
        timeline += max(0.0, duration - VEGAS_CROSSFADE_SECONDS)
    output_path.write_text(json.dumps({"project": project_payload, "clips": clips}, ensure_ascii=False, indent=2), encoding="utf-8")
    return len(clips)
