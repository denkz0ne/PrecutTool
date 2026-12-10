from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from .blockfront_matches import DEFAULT_MATCH_SOURCE_URL


CLIP_STATUSES = {"draft", "candidate", "selected", "used", "rejected"}
VIDEO_REVIEW_STATUSES = {"new", "in_progress", "done"}
SCHEMA_VERSION = 3


SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS projects (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  input_dir TEXT NOT NULL DEFAULT '',
  work_dir TEXT NOT NULL DEFAULT '',
  export_dir TEXT NOT NULL DEFAULT 'data',
  vegas_json TEXT NOT NULL DEFAULT 'data/vegas_approved_highlights.json',
  file_filters TEXT NOT NULL DEFAULT '.mp4, .mkv, .mov, .m4v',
  vegas_project_path TEXT NOT NULL DEFAULT '',
  render_dirs TEXT NOT NULL DEFAULT '',
  settings_json TEXT NOT NULL DEFAULT '{}',
  archived INTEGER NOT NULL DEFAULT 0,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS videos (
  id INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL DEFAULT 1 REFERENCES projects(id) ON DELETE CASCADE,
  path TEXT NOT NULL UNIQUE,
  sha256 TEXT NOT NULL,
  size_bytes INTEGER NOT NULL,
  duration REAL NOT NULL,
  fps REAL NOT NULL,
  width INTEGER NOT NULL,
  height INTEGER NOT NULL,
  video_codec TEXT NOT NULL,
  audio_codec TEXT NOT NULL,
  audio_channels INTEGER,
  review_status TEXT NOT NULL DEFAULT 'new',
  recording_time_utc TEXT NOT NULL DEFAULT '',
  recording_time_source TEXT NOT NULL DEFAULT 'unknown',
  blockfront_match_id TEXT NOT NULL DEFAULT '',
  match_snapshot_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_videos_hash_size ON videos(sha256, size_bytes);
CREATE TABLE IF NOT EXISTS video_scan_aliases (
  path_key TEXT PRIMARY KEY,
  video_id INTEGER NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
  sha256 TEXT NOT NULL,
  size_bytes INTEGER NOT NULL,
  mtime_ns INTEGER NOT NULL,
  ctime_ns INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY,
  video_id INTEGER NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
  timestamp REAL NOT NULL,
  event_type TEXT NOT NULL,
  confidence REAL NOT NULL,
  signals_json TEXT NOT NULL,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS highlights (
  id INTEGER PRIMARY KEY,
  video_id INTEGER NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
  start REAL NOT NULL,
  end REAL NOT NULL,
  category TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'draft',
  tags TEXT NOT NULL DEFAULT '',
  notes TEXT NOT NULL DEFAULT '',
  confidence REAL NOT NULL,
  approved INTEGER,
  kills_json TEXT NOT NULL,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS activity_logs (
  id INTEGER PRIMARY KEY,
  created_at TEXT NOT NULL,
  message TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS vegas_export_jobs (
  id INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL,
  project_name TEXT NOT NULL,
  clip_ids_json TEXT NOT NULL,
  manifest_json TEXT NOT NULL,
  veg_path TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'started' CHECK (state IN ('started', 'succeeded', 'failed')),
  error TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  completed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_vegas_export_jobs_project_created
  ON vegas_export_jobs(project_id, created_at DESC);
CREATE TABLE IF NOT EXISTS detection_proposals (
  id INTEGER PRIMARY KEY,
  video_id INTEGER NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
  detector_version TEXT NOT NULL,
  baseline_events_json TEXT NOT NULL,
  proposed_events_json TEXT NOT NULL,
  proposed_clips_json TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending',
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS detection_jobs (
  video_id INTEGER PRIMARY KEY REFERENCES videos(id) ON DELETE CASCADE,
  mode TEXT NOT NULL DEFAULT 'detect',
  state TEXT NOT NULL,
  error TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS final_renders (
  id INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  path TEXT NOT NULL,
  size_bytes INTEGER NOT NULL DEFAULT 0,
  mtime_ns INTEGER NOT NULL DEFAULT 0,
  duration REAL NOT NULL DEFAULT 0,
  width INTEGER NOT NULL DEFAULT 0,
  height INTEGER NOT NULL DEFAULT 0,
  video_codec TEXT NOT NULL DEFAULT '',
  state TEXT NOT NULL DEFAULT 'checking',
  last_seen_at REAL NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(project_id, path)
);
CREATE TABLE IF NOT EXISTS app_settings (
  key TEXT PRIMARY KEY,
  value_json TEXT NOT NULL,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS blockfront_matches (
  match_id TEXT PRIMARY KEY,
  match_json TEXT NOT NULL,
  first_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS blockfront_match_sync (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  state TEXT NOT NULL DEFAULT 'never',
  last_attempt_at TEXT NOT NULL DEFAULT '',
  last_success_at TEXT NOT NULL DEFAULT '',
  error TEXT NOT NULL DEFAULT '',
  fetched_count INTEGER NOT NULL DEFAULT 0
);
INSERT OR IGNORE INTO blockfront_match_sync(id) VALUES (1);
"""


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        version = _reject_newer_schema(conn)
        if version < SCHEMA_VERSION and conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1").fetchone():
            backup_dir = db_path.parent / "backups"
            backup_dir.mkdir(exist_ok=True)
            snapshot = backup_dir / f"before-schema-{SCHEMA_VERSION}-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}.sqlite"
            backup = sqlite3.connect(snapshot)
            try:
                conn.backup(backup)
            finally:
                backup.close()
        conn.executescript(SCHEMA)
        migrate(conn)
        return conn
    except Exception:
        conn.close()
        raise


def _reject_newer_schema(conn: sqlite3.Connection) -> int:
    version = int(conn.execute("PRAGMA user_version").fetchone()[0])
    if version > SCHEMA_VERSION:
        raise ValueError(
            f"Database schema version {version} is newer than this app supports ({SCHEMA_VERSION})."
        )
    return version


def migrate(conn: sqlite3.Connection) -> None:
    version = _reject_newer_schema(conn)
    default_project_id(conn)
    project_columns = {row["name"] for row in conn.execute("PRAGMA table_info(projects)").fetchall()}
    project_migrations = {
        "export_dir": "ALTER TABLE projects ADD COLUMN export_dir TEXT NOT NULL DEFAULT 'data'",
        "vegas_json": "ALTER TABLE projects ADD COLUMN vegas_json TEXT NOT NULL DEFAULT 'data/vegas_approved_highlights.json'",
        "file_filters": "ALTER TABLE projects ADD COLUMN file_filters TEXT NOT NULL DEFAULT '.mp4, .mkv, .mov, .m4v'",
        "archived": "ALTER TABLE projects ADD COLUMN archived INTEGER NOT NULL DEFAULT 0",
        "vegas_project_path": "ALTER TABLE projects ADD COLUMN vegas_project_path TEXT NOT NULL DEFAULT ''",
        "render_dirs": "ALTER TABLE projects ADD COLUMN render_dirs TEXT NOT NULL DEFAULT ''",
        "settings_json": "ALTER TABLE projects ADD COLUMN settings_json TEXT NOT NULL DEFAULT '{}'",
    }
    for column, statement in project_migrations.items():
        if column not in project_columns:
            conn.execute(statement)
    highlight_columns = {row["name"] for row in conn.execute("PRAGMA table_info(highlights)").fetchall()}
    highlight_migrations = {
        "status": "ALTER TABLE highlights ADD COLUMN status TEXT NOT NULL DEFAULT 'draft'",
        "tags": "ALTER TABLE highlights ADD COLUMN tags TEXT NOT NULL DEFAULT ''",
        "notes": "ALTER TABLE highlights ADD COLUMN notes TEXT NOT NULL DEFAULT ''",
    }
    for column, statement in highlight_migrations.items():
        if column not in highlight_columns:
            conn.execute(statement)
    video_columns = {row["name"] for row in conn.execute("PRAGMA table_info(videos)").fetchall()}
    video_migrations = {
        "review_status": "ALTER TABLE videos ADD COLUMN review_status TEXT NOT NULL DEFAULT 'new'",
        "project_id": "ALTER TABLE videos ADD COLUMN project_id INTEGER NOT NULL DEFAULT 1 REFERENCES projects(id) ON DELETE CASCADE",
        "recording_time_utc": "ALTER TABLE videos ADD COLUMN recording_time_utc TEXT NOT NULL DEFAULT ''",
        "recording_time_source": "ALTER TABLE videos ADD COLUMN recording_time_source TEXT NOT NULL DEFAULT 'unknown'",
        "blockfront_match_id": "ALTER TABLE videos ADD COLUMN blockfront_match_id TEXT NOT NULL DEFAULT ''",
        "match_snapshot_json": "ALTER TABLE videos ADD COLUMN match_snapshot_json TEXT NOT NULL DEFAULT '{}'",
    }
    for column, statement in video_migrations.items():
        if column not in video_columns:
            conn.execute(statement)
    conn.execute("UPDATE highlights SET status = 'selected' WHERE approved = 1 AND status IN ('candidate', 'manual')")
    if version < 3:
        conn.execute("UPDATE highlights SET status = 'draft' WHERE status = 'rejected'")
    conn.execute("UPDATE highlights SET status = 'draft' WHERE status IN ('manual', 'exported', 'reserve')")
    conn.execute("UPDATE highlights SET status = 'draft' WHERE status NOT IN ('draft', 'candidate', 'selected', 'used', 'rejected')")
    conn.execute("UPDATE videos SET review_status = 'new' WHERE review_status NOT IN ('new', 'in_progress', 'done')")
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    conn.commit()


def default_project_id(conn: sqlite3.Connection) -> int:
    conn.execute(
        """
        INSERT INTO projects(id, name, input_dir, work_dir)
        VALUES(1, 'BlockFront', '', '')
        ON CONFLICT(id) DO NOTHING
        """
    )
    conn.commit()
    return 1


def add_activity_log(conn: sqlite3.Connection, message: str) -> None:
    value = message.strip()
    if not value:
        return
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute("INSERT INTO activity_logs(created_at, message) VALUES(?, ?)", (created_at, value))
    conn.execute(
        "DELETE FROM activity_logs WHERE id NOT IN (SELECT id FROM activity_logs ORDER BY id DESC LIMIT 100)"
    )
    conn.commit()


def recent_activity_logs(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT created_at, message FROM activity_logs ORDER BY id ASC LIMIT 100").fetchall()


def upsert_video(conn: sqlite3.Connection, row: dict[str, Any], *, commit: bool = True) -> int:
    existing = conn.execute("SELECT id FROM videos WHERE sha256 = ? AND size_bytes = ?", (row["sha256"], row["size_bytes"])).fetchone()
    if existing:
        return int(existing["id"])
    conn.execute(
        """
        INSERT INTO videos(project_id, path, sha256, size_bytes, duration, fps, width, height, video_codec, audio_codec, audio_channels, recording_time_utc, recording_time_source)
        VALUES(:project_id, :path, :sha256, :size_bytes, :duration, :fps, :width, :height, :video_codec, :audio_codec, :audio_channels, :recording_time_utc, :recording_time_source)
        ON CONFLICT(path) DO UPDATE SET
          project_id=excluded.project_id,
          sha256=excluded.sha256,
          size_bytes=excluded.size_bytes,
          duration=excluded.duration,
          fps=excluded.fps,
          width=excluded.width,
          height=excluded.height,
          video_codec=excluded.video_codec,
          audio_codec=excluded.audio_codec,
          audio_channels=excluded.audio_channels
        """,
        {**row, "project_id": row["project_id"] if "project_id" in row else default_project_id(conn), "recording_time_utc": row.get("recording_time_utc", ""), "recording_time_source": row.get("recording_time_source", "unknown")},
    )
    if commit:
        conn.commit()
    return int(conn.execute("SELECT id FROM videos WHERE path = ?", (row["path"],)).fetchone()["id"])


def replace_events(conn: sqlite3.Connection, video_id: int, events: list[dict[str, Any]]) -> None:
    conn.execute("DELETE FROM events WHERE video_id = ?", (video_id,))
    conn.executemany(
        "INSERT INTO events(video_id, timestamp, event_type, confidence, signals_json) VALUES(?, ?, ?, ?, ?)",
        [(video_id, e["timestamp"], e["event_type"], e["confidence"], json.dumps(e["signals"], ensure_ascii=False)) for e in events],
    )
    conn.commit()


def save_detection_proposal(conn: sqlite3.Connection, video_id: int, detector_version: str, events: list[dict[str, Any]], clips: list[dict[str, Any]]) -> int:
    baseline = [
        {"timestamp": row["timestamp"], "event_type": row["event_type"], "confidence": row["confidence"], "signals": json.loads(row["signals_json"])}
        for row in conn.execute("SELECT timestamp, event_type, confidence, signals_json FROM events WHERE video_id = ? ORDER BY timestamp, id", (video_id,)).fetchall()
    ]
    cursor = conn.execute(
        "INSERT INTO detection_proposals(video_id, detector_version, baseline_events_json, proposed_events_json, proposed_clips_json) VALUES(?, ?, ?, ?, ?)",
        (video_id, detector_version, json.dumps(baseline, ensure_ascii=False), json.dumps(events, ensure_ascii=False), json.dumps(clips, ensure_ascii=False)),
    )
    conn.commit()
    return int(cursor.lastrowid)


def latest_detection_proposal(conn: sqlite3.Connection, video_id: int) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM detection_proposals WHERE video_id = ? ORDER BY id DESC LIMIT 1", (video_id,)).fetchone()
    if not row:
        return None
    return {
        "id": row["id"],
        "video_id": row["video_id"],
        "detector_version": row["detector_version"],
        "baseline_events": json.loads(row["baseline_events_json"]),
        "proposed_events": json.loads(row["proposed_events_json"]),
        "proposed_clips": json.loads(row["proposed_clips_json"]),
        "status": row["status"],
        "created_at": row["created_at"],
    }


def apply_detection_proposal(conn: sqlite3.Connection, video_id: int, proposal_id: int) -> dict[str, int] | None:
    """Append a pending detector proposal while preserving all existing review data."""
    proposal = conn.execute(
        "SELECT proposed_events_json, proposed_clips_json FROM detection_proposals WHERE id=? AND video_id=? AND status='pending'",
        (proposal_id, video_id),
    ).fetchone()
    if proposal is None:
        return None
    events = json.loads(proposal["proposed_events_json"])
    clips = json.loads(proposal["proposed_clips_json"])
    existing_events = conn.execute(
        "SELECT timestamp, event_type FROM events WHERE video_id=?", (video_id,)
    ).fetchall()
    event_keys = {(round(float(row["timestamp"]), 3), str(row["event_type"])) for row in existing_events}
    existing_clips = conn.execute(
        "SELECT start, end FROM highlights WHERE video_id=?", (video_id,)
    ).fetchall()
    clip_ranges = {(round(float(row["start"]), 3), round(float(row["end"]), 3)) for row in existing_clips}

    events_to_add = []
    for event in events:
        key = (round(float(event["timestamp"]), 3), str(event["event_type"]))
        if key in event_keys:
            continue
        event_keys.add(key)
        events_to_add.append((video_id, event["timestamp"], event["event_type"], event["confidence"], json.dumps(event.get("signals", {}), ensure_ascii=False)))

    clips_to_add = []
    for clip in clips:
        start, end = round(float(clip["start"]), 3), round(float(clip["end"]), 3)
        if start < 0 or end <= start:
            continue
        key = (start, end)
        if key in clip_ranges:
            continue
        clip_ranges.add(key)
        clips_to_add.append((
            video_id, start, end, str(clip.get("category") or "HIGHLIGHT"), "draft",
            str(clip.get("tags") or ""), str(clip.get("notes") or "AUTO_SCORE: accepted detection proposal"),
            float(clip.get("confidence") or 0), 0, json.dumps(clip.get("kills", []), ensure_ascii=False),
        ))

    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.executemany(
            "INSERT INTO events(video_id, timestamp, event_type, confidence, signals_json) VALUES(?, ?, ?, ?, ?)",
            events_to_add,
        )
        conn.executemany(
            "INSERT INTO highlights(video_id, start, end, category, status, tags, notes, confidence, approved, kills_json) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            clips_to_add,
        )
        cursor = conn.execute("UPDATE detection_proposals SET status='applied' WHERE id=? AND video_id=? AND status='pending'", (proposal_id, video_id))
        if cursor.rowcount == 0:
            conn.rollback()
            return None
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"events_added": len(events_to_add), "clips_added": len(clips_to_add)}


def set_detection_job(conn: sqlite3.Connection, video_id: int, state: str, mode: str = "detect", error: str = "", *, commit: bool = True) -> None:
    conn.execute(
        """INSERT INTO detection_jobs(video_id, mode, state, error, updated_at) VALUES(?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(video_id) DO UPDATE SET mode=excluded.mode, state=excluded.state, error=excluded.error, updated_at=CURRENT_TIMESTAMP""",
        (video_id, mode, state, error[:2000]),
    )
    if commit:
        conn.commit()


def recover_detection_jobs(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Return queued jobs and recover interrupted workers as queued after restart."""
    conn.execute("UPDATE detection_jobs SET state='queued', error='', updated_at=CURRENT_TIMESTAMP WHERE state='detecting'")
    conn.commit()
    return [dict(row) for row in conn.execute("SELECT video_id, mode, state, error FROM detection_jobs WHERE state='queued' ORDER BY updated_at, video_id")]


DEFAULT_APP_SETTINGS: dict[str, Any] = {
    "auto_detect_on_scan": True,
    "final_render_stability_seconds": 2.0,
    "final_render_max_depth": 2,
    "preview_volume": 1.0,
    "ui_scale": 1.0,
    "keyboard_shortcuts": {},
    "last_active_project_id": 1,
    "vegas_width": 1080,
    "vegas_height": 1920,
    "vegas_fps": 60.0,
    "slow_motion_high_fps": True,
    "processing_gpu": False,
    "clip_name_pattern": "{map} - {event_type} - {date} {time}",
    "blockfront_match_enabled": True,
    "blockfront_match_source_url": DEFAULT_MATCH_SOURCE_URL,
    "blockfront_player_uuid": "",
    "blockfront_api_base_url": "https://api.blocklytics.naknu.li/v1/",
    "blockfront_api_key": "",
    "viewer_sync_enabled": False,
    "viewer_sync_url": "",
    "viewer_sync_token": "",
    "viewer_sync_media_root": r"\\mamut\exos\media\video\_gaming",
    "match_padding_before_seconds": 120.0,
    "match_padding_after_seconds": 120.0,
}


def get_app_settings(conn: sqlite3.Connection) -> dict[str, Any]:
    values = dict(DEFAULT_APP_SETTINGS)
    for row in conn.execute("SELECT key, value_json FROM app_settings"):
        if row["key"] in values:
            values[row["key"]] = json.loads(row["value_json"])
    return values


def save_app_settings(conn: sqlite3.Connection, values: dict[str, Any]) -> dict[str, Any]:
    settings = get_app_settings(conn)
    for key, value in values.items():
        if key not in DEFAULT_APP_SETTINGS:
            raise ValueError(f"Unsupported setting: {key}")
        if key == "clip_name_pattern":
            from .clip_naming import validate_clip_name_pattern
            value = validate_clip_name_pattern(value)
        elif key == "blockfront_player_uuid":
            if not isinstance(value, str) or len(value) > 100:
                raise ValueError("blockfront_player_uuid must be text up to 100 characters")
            value = value.strip()
        elif key == "blockfront_match_source_url":
            from .blockfront_matches import normalize_match_source_url
            value = normalize_match_source_url(value)
        elif key == "blockfront_api_base_url":
            from .blockfront_matches import normalize_api_base_url
            value = normalize_api_base_url(value)
        elif key == "blockfront_api_key":
            if not isinstance(value, str) or len(value) > 1024:
                raise ValueError("blockfront_api_key must be text up to 1024 characters")
            value = value.strip()
        elif key == "viewer_sync_enabled":
            if not isinstance(value, bool):
                raise ValueError("viewer_sync_enabled must be boolean")
        elif key == "viewer_sync_url":
            if not isinstance(value, str) or len(value) > 2048:
                raise ValueError("viewer_sync_url must be text up to 2048 characters")
            value = value.strip().rstrip("/")
            if value:
                from urllib.parse import urlsplit
                parsed = urlsplit(value)
                if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
                    raise ValueError("viewer_sync_url must be an HTTP(S) base URL without credentials, query, or fragment")
        elif key == "viewer_sync_token":
            if not isinstance(value, str) or len(value) > 1024:
                raise ValueError("viewer_sync_token must be text up to 1024 characters")
            value = value.strip()
        elif key == "viewer_sync_media_root":
            if not isinstance(value, str) or not value.strip() or len(value) > 2048:
                raise ValueError("viewer_sync_media_root must be a non-empty path up to 2048 characters")
            value = value.strip().rstrip("\\/")
        if key == "keyboard_shortcuts":
            from .keyboard_shortcuts import validate_shortcuts
            if not isinstance(value, dict):
                raise ValueError("keyboard_shortcuts must be a command mapping")
            value = validate_shortcuts({**settings[key], **value})
        if key in {"clip_name_pattern", "blockfront_match_source_url", "blockfront_player_uuid", "blockfront_api_base_url", "blockfront_api_key", "viewer_sync_url", "viewer_sync_token", "viewer_sync_media_root", "keyboard_shortcuts"}:
            pass
        elif key in {"auto_detect_on_scan", "slow_motion_high_fps", "blockfront_match_enabled", "processing_gpu", "viewer_sync_enabled"}:
            if not isinstance(value, bool):
                raise ValueError(f"{key} must be boolean")
        elif key == "last_active_project_id":
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError("last_active_project_id must be a positive whole number")
        else:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{key} must be numeric")
            bounds = {
                "final_render_stability_seconds": (1, 60),
                "final_render_max_depth": (0, 6),
                "preview_volume": (0, 1),
                "ui_scale": (0.8, 1.5),
                "vegas_width": (320, 7680),
                "vegas_height": (320, 7680),
                "vegas_fps": (1, 240),
                "match_padding_before_seconds": (0, 86400),
                "match_padding_after_seconds": (0, 86400),
            }
            lower, upper = bounds[key]
            if not lower <= value <= upper:
                raise ValueError(f"{key} must be between {lower} and {upper}")
            if key in {"final_render_max_depth", "vegas_width", "vegas_height"} and int(value) != value:
                raise ValueError(f"{key} must be a whole number")
        settings[key] = value
        conn.execute(
            "INSERT INTO app_settings(key, value_json, updated_at) VALUES(?, ?, CURRENT_TIMESTAMP) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=CURRENT_TIMESTAMP",
            (key, json.dumps(value)),
        )
    conn.commit()
    return settings


def upsert_blockfront_matches(conn: sqlite3.Connection, matches: list[dict[str, Any]]) -> int:
    for match in matches:
        conn.execute(
            """INSERT INTO blockfront_matches(match_id, match_json) VALUES(?, ?)
               ON CONFLICT(match_id) DO UPDATE SET match_json=excluded.match_json, last_seen_at=CURRENT_TIMESTAMP""",
            (str(match["match_id"]), json.dumps(match, ensure_ascii=False)),
        )
    conn.commit()
    return len(matches)


def list_blockfront_matches(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [json.loads(row["match_json"]) for row in conn.execute("SELECT match_json FROM blockfront_matches ORDER BY json_extract(match_json, '$.ended_at') DESC")]


def update_blockfront_match_sync(conn: sqlite3.Connection, state: str, error: str = "", fetched_count: int = 0) -> None:
    if state == "success":
        conn.execute("UPDATE blockfront_match_sync SET state=?, last_attempt_at=CURRENT_TIMESTAMP, last_success_at=CURRENT_TIMESTAMP, error='', fetched_count=? WHERE id=1", (state, fetched_count))
    else:
        conn.execute("UPDATE blockfront_match_sync SET state=?, last_attempt_at=CURRENT_TIMESTAMP, error=?, fetched_count=? WHERE id=1", (state, error[:1000], fetched_count))
    conn.commit()


def get_blockfront_match_sync(conn: sqlite3.Connection) -> dict[str, Any]:
    row = conn.execute("SELECT state, last_attempt_at, last_success_at, error, fetched_count FROM blockfront_match_sync WHERE id=1").fetchone()
    return dict(row) if row else {"state": "never", "last_attempt_at": "", "last_success_at": "", "error": "", "fetched_count": 0}


def set_video_match(conn: sqlite3.Connection, video_id: int, match: dict[str, Any] | None) -> None:
    match_id = str(match["match_id"]) if match else ""
    snapshot = json.dumps(match or {}, ensure_ascii=False)
    if conn.execute("UPDATE videos SET blockfront_match_id=?, match_snapshot_json=? WHERE id=?", (match_id, snapshot, video_id)).rowcount != 1:
        raise ValueError("Video not found")
    conn.commit()


def validate_project_settings(values: dict[str, Any]) -> dict[str, Any]:
    allowed = {
        "final_render_stability_seconds": (1, 60),
        "final_render_max_depth": (0, 6),
        "vegas_width": (320, 7680),
        "vegas_height": (320, 7680),
        "vegas_fps": (1, 240),
    }
    normalized: dict[str, Any] = {}
    for key, value in values.items():
        if key in {"detector_profile", "export_profile"}:
            from .workflow_preferences import validate_detector, validate_export
            if value is not None:
                normalized[key] = validate_detector(value) if key == "detector_profile" else validate_export(value)
            continue
        if key not in allowed:
            raise ValueError(f"Unsupported project setting: {key}")
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{key} must be numeric or null to inherit the global setting")
        lower, upper = allowed[key]
        if not lower <= value <= upper:
            raise ValueError(f"{key} must be between {lower} and {upper}")
        if key in {"final_render_max_depth", "vegas_width", "vegas_height"} and int(value) != value:
            raise ValueError(f"{key} must be a whole number")
        normalized[key] = int(value) if key in {"final_render_max_depth", "vegas_width", "vegas_height"} else float(value)
    return normalized


def replace_highlights(conn: sqlite3.Connection, video_id: int, highlights: list[dict[str, Any]]) -> None:
    conn.execute("DELETE FROM highlights WHERE video_id = ?", (video_id,))
    conn.executemany(
        """
        INSERT INTO highlights(video_id, start, end, category, status, tags, notes, confidence, approved, kills_json)
        VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                video_id,
                h["start"],
                h["end"],
                h["category"],
                h.get("status", "draft"),
                h.get("tags", "auto"),
                h.get("notes", ""),
                h["confidence"],
                None,
                json.dumps(h["kills"], ensure_ascii=False),
            )
            for h in highlights
        ],
    )
    conn.commit()


def replace_detected_highlights(conn: sqlite3.Connection, video_id: int, highlights: list[dict[str, Any]]) -> None:
    """Replace only clips created by the score-HUD detector for one video."""
    conn.execute("DELETE FROM highlights WHERE video_id = ? AND notes LIKE 'AUTO_SCORE:%'", (video_id,))
    conn.executemany(
        """
        INSERT INTO highlights(video_id, start, end, category, status, tags, notes, confidence, kills_json, approved)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
        """,
        [
            (
                video_id,
                h["start"],
                h["end"],
                h["category"],
                h.get("status", "draft"),
                h.get("tags", "kill"),
                h.get("notes", "AUTO_SCORE:"),
                h["confidence"],
                json.dumps(h.get("kills", [])),
            )
            for h in highlights
        ],
    )
    conn.commit()


def set_review(
    conn: sqlite3.Connection,
    highlight_id: int,
    approved: bool | None,
    start: float,
    end: float,
    category: str | None = None,
    status: str | None = None,
    tags: str | None = None,
    notes: str | None = None,
) -> None:
    if status is not None and status not in CLIP_STATUSES:
        raise ValueError(f"Unsupported clip status: {status}")
    explicit_decision = status is not None or approved is not None
    value = None if approved is None else int(approved)
    if category is None:
        row = conn.execute("SELECT category, status, tags, notes FROM highlights WHERE id = ?", (highlight_id,)).fetchone()
        category = row["category"] if row else "HIGHLIGHT"
        status = status if status is not None else (row["status"] if row else "draft")
        tags = tags if tags is not None else (row["tags"] if row else "")
        notes = notes if notes is not None else (row["notes"] if row else "")
    else:
        row = conn.execute("SELECT status, tags, notes FROM highlights WHERE id = ?", (highlight_id,)).fetchone()
        status = status if status is not None else (row["status"] if row else "draft")
        tags = tags if tags is not None else (row["tags"] if row else "")
        notes = notes if notes is not None else (row["notes"] if row else "")
    conn.execute(
        """
        UPDATE highlights
        SET approved = ?, start = ?, end = ?, category = ?, status = ?, tags = ?, notes = ?, updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (value, start, end, category, status, tags, notes, highlight_id),
    )
    if explicit_decision:
        protect_pending_export_decision(conn, highlight_id)
    conn.commit()


def add_highlight(conn: sqlite3.Connection, video_id: int, start: float, end: float, category: str = "HIGHLIGHT", status: str = "draft", tags: str = "", notes: str = "") -> int:
    if status not in CLIP_STATUSES:
        raise ValueError(f"Unsupported clip status: {status}")
    cursor = conn.execute(
        """
        INSERT INTO highlights(video_id, start, end, category, status, tags, notes, confidence, approved, kills_json)
        VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (video_id, start, end, category, status, tags, notes, 1.0, None, "[]"),
    )
    conn.commit()
    return int(cursor.lastrowid)


def delete_highlight(conn: sqlite3.Connection, highlight_id: int) -> None:
    conn.execute("DELETE FROM highlights WHERE id = ?", (highlight_id,))
    conn.commit()


def delete_video_record(conn: sqlite3.Connection, video_id: int) -> None:
    conn.execute("DELETE FROM events WHERE video_id = ?", (video_id,))
    conn.execute("DELETE FROM highlights WHERE video_id = ?", (video_id,))
    conn.execute("DELETE FROM video_scan_aliases WHERE video_id = ?", (video_id,))
    conn.execute("DELETE FROM videos WHERE id = ?", (video_id,))
    conn.commit()


def set_video_review_status(conn: sqlite3.Connection, video_id: int, review_status: str) -> None:
    if review_status not in VIDEO_REVIEW_STATUSES:
        raise ValueError(f"Unsupported video review status: {review_status}")
    cursor = conn.execute("UPDATE videos SET review_status = ? WHERE id = ?", (review_status, video_id))
    if cursor.rowcount == 0:
        raise ValueError("Video not found")
    conn.commit()


def mark_highlights_used(conn: sqlite3.Connection, highlight_ids: list[int], project_id: int | None = None) -> int:
    """Mark only the exported highlights as used, optionally within one project."""
    ids = sorted({int(highlight_id) for highlight_id in highlight_ids if int(highlight_id) > 0})
    if not ids:
        return 0
    placeholders = ", ".join("?" for _ in ids)
    project_filter = "" if project_id is None else " AND video_id IN (SELECT id FROM videos WHERE project_id = ?)"
    params: tuple[int, ...] = (*ids,) if project_id is None else (*ids, project_id)
    cursor = conn.execute(
        f"""
        UPDATE highlights
        SET status = 'used', approved = 1, updated_at = CURRENT_TIMESTAMP
        WHERE id IN ({placeholders}){project_filter}
        """,
        params,
    )
    conn.commit()
    return int(cursor.rowcount)


def protect_pending_export_decision(conn: sqlite3.Connection, highlight_id: int) -> None:
    """Keep explicit decisions made during export; leave its manifest immutable."""
    for job in conn.execute("SELECT id, clip_ids_json FROM vegas_export_jobs WHERE state='started'").fetchall():
        if highlight_id not in json.loads(job["clip_ids_json"]):
            continue
        key = f"export-review-overrides:{job['id']}"
        existing = conn.execute("SELECT value_json FROM app_settings WHERE key=?", (key,)).fetchone()
        ids = set(json.loads(existing["value_json"])) if existing else set()
        ids.add(highlight_id)
        conn.execute("INSERT INTO app_settings(key,value_json) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,updated_at=CURRENT_TIMESTAMP", (key,json.dumps(sorted(ids))))


def create_vegas_export_job(
    conn: sqlite3.Connection,
    project_id: int,
    highlight_ids: list[int],
    manifest: dict[str, Any],
    veg_path: str,
) -> int:
    """Persist an export attempt and the exact clip manifest before invoking VEGAS."""
    ids = sorted({int(highlight_id) for highlight_id in highlight_ids if int(highlight_id) > 0})
    if not ids:
        raise ValueError("An export job must include at least one clip.")
    project = conn.execute("SELECT name FROM projects WHERE id = ?", (project_id,)).fetchone()
    if project is None:
        raise ValueError("Project not found.")
    placeholders = ", ".join("?" for _ in ids)
    matching = conn.execute(
        f"""SELECT h.id FROM highlights h JOIN videos v ON v.id = h.video_id
            WHERE v.project_id = ? AND h.id IN ({placeholders})""",
        (project_id, *ids),
    ).fetchall()
    if {int(row["id"]) for row in matching} != set(ids):
        raise ValueError("One or more export clips are outside the project.")
    cursor = conn.execute(
        """INSERT INTO vegas_export_jobs
           (project_id, project_name, clip_ids_json, manifest_json, veg_path, state)
           VALUES (?, ?, ?, ?, ?, 'started')""",
        (project_id, str(project["name"]), json.dumps(ids), json.dumps(manifest, ensure_ascii=False), veg_path),
    )
    conn.execute("DELETE FROM app_settings WHERE key=?", (f"export-review-overrides:{cursor.lastrowid}",))
    conn.commit()
    return int(cursor.lastrowid)


def set_vegas_export_target(conn: sqlite3.Connection, job_id: int, veg_path: str) -> None:
    cursor = conn.execute(
        "UPDATE vegas_export_jobs SET veg_path = ? WHERE id = ? AND state = 'started'",
        (veg_path, job_id),
    )
    if cursor.rowcount == 0:
        raise ValueError("Export job is missing or already finished.")
    conn.commit()


def finish_vegas_export(conn: sqlite3.Connection, job_id: int, *, success: bool, error: str = "") -> int:
    """Finish an export attempt; only a confirmed VEGAS save marks clips Used."""
    state = "succeeded" if success else "failed"
    conn.execute("BEGIN IMMEDIATE")
    marked_used = 0
    try:
        job = conn.execute(
            "SELECT project_id, clip_ids_json, state FROM vegas_export_jobs WHERE id = ?",
            (job_id,),
        ).fetchone()
        if job is None or job["state"] != "started":
            raise ValueError("Export job is missing or already finished.")
        if success:
            ids = [int(value) for value in json.loads(job["clip_ids_json"])]
            overridden = conn.execute("SELECT value_json FROM app_settings WHERE key=?", (f"export-review-overrides:{job_id}",)).fetchone()
            protected = set(json.loads(overridden["value_json"])) if overridden else set()
            ids = [clip_id for clip_id in ids if clip_id not in protected]
            if ids:
                placeholders = ", ".join("?" for _ in ids)
                cursor = conn.execute(
                    f"""UPDATE highlights SET status='used', approved=1, updated_at=CURRENT_TIMESTAMP
                        WHERE id IN ({placeholders})
                          AND video_id IN (SELECT id FROM videos WHERE project_id = ?)""",
                    (*ids, int(job["project_id"])),
                )
                marked_used = int(cursor.rowcount)
        conn.execute(
            """UPDATE vegas_export_jobs
               SET state = ?, error = ?, completed_at = CURRENT_TIMESTAMP
               WHERE id = ?""",
            (state, "" if success else error[:2000], job_id),
        )
        conn.commit()
        return marked_used
    except Exception:
        conn.rollback()
        raise


def recent_vegas_export_jobs(conn: sqlite3.Connection, project_id: int, limit: int = 50) -> list[sqlite3.Row]:
    limit = max(1, min(200, int(limit)))
    return conn.execute(
        """SELECT id, project_id, project_name, clip_ids_json, manifest_json, veg_path,
                  state, error, created_at, completed_at
           FROM vegas_export_jobs WHERE project_id = ?
           ORDER BY id DESC LIMIT ?""",
        (project_id, limit),
    ).fetchall()


def recover_interrupted_vegas_exports(conn: sqlite3.Connection) -> int:
    cursor = conn.execute(
        """UPDATE vegas_export_jobs
           SET state='failed', error='Application stopped before confirming this export.',
               completed_at=CURRENT_TIMESTAMP
           WHERE state='started'"""
    )
    conn.commit()
    return int(cursor.rowcount)
