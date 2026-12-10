from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import threading
import time
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

from .db import connect, get_app_settings

LOG = logging.getLogger(__name__)
DEFAULT_MEDIA_ROOT = r"\\mamut\exos\media\video\_gaming"
SYNC_INTERVAL_SECONDS = 30
REQUEST_TIMEOUT_SECONDS = 20


def _json_value(value: Any, fallback: Any) -> Any:
    if value is None or value == "":
        return fallback
    try:
        return json.loads(value) if isinstance(value, str) else value
    except (TypeError, json.JSONDecodeError):
        return fallback


def _media_relative_path(source: str, root: str) -> str:
    path = PureWindowsPath(str(source))
    prefix = PureWindowsPath(str(root))
    path_parts = path.parts
    prefix_parts = prefix.parts
    if len(path_parts) <= len(prefix_parts) or tuple(part.casefold() for part in path_parts[:len(prefix_parts)]) != tuple(part.casefold() for part in prefix_parts):
        raise ValueError("A video path is outside the configured Mamut gaming share.")
    relative_parts = path_parts[len(prefix_parts):]
    if any(part in {"", ".", ".."} for part in relative_parts):
        raise ValueError("A video path cannot be safely mapped to the Mamut gaming share.")
    relative = PurePosixPath(*relative_parts).as_posix()
    if relative.startswith("/") or "\\" in relative or any(part == ".." for part in relative.split("/")):
        raise ValueError("A video path cannot be safely mapped to the Mamut gaming share.")
    return relative


def _snapshot(db: sqlite3.Connection, project_row: sqlite3.Row, media_root: str) -> dict[str, Any]:
    project_id = int(project_row["id"])
    video_rows = db.execute(
        """SELECT id, path, sha256, size_bytes, duration, fps, width, height,
                  video_codec, audio_codec, audio_channels, review_status,
                  recording_time_utc, recording_time_source, blockfront_match_id,
                  match_snapshot_json, created_at
           FROM videos WHERE project_id=? ORDER BY id""",
        (project_id,),
    ).fetchall()
    videos = []
    video_ids: list[int] = []
    for row in video_rows:
        video_id = int(row["id"])
        video_ids.append(video_id)
        videos.append({
            "id": str(video_id),
            "media_path": _media_relative_path(row["path"], media_root),
            "sha256": row["sha256"],
            "size_bytes": row["size_bytes"],
            "duration": row["duration"],
            "fps": row["fps"],
            "width": row["width"],
            "height": row["height"],
            "video_codec": row["video_codec"],
            "audio_codec": row["audio_codec"],
            "audio_channels": row["audio_channels"],
            "review_status": row["review_status"],
            "recording_time_utc": row["recording_time_utc"],
            "recording_time_source": row["recording_time_source"],
            "blockfront_match_id": row["blockfront_match_id"],
            "match_snapshot_json": _json_value(row["match_snapshot_json"], {}),
            "created_at": row["created_at"],
        })
    events = [
        {
            "id": str(row["id"]),
            "video_id": str(row["video_id"]),
            "timestamp": row["timestamp"],
            "event_type": row["event_type"],
            "confidence": row["confidence"],
            "signals": _json_value(row["signals_json"], {}),
            "created_at": row["created_at"],
        }
        for row in db.execute(
            """SELECT e.id, e.video_id, e.timestamp, e.event_type, e.confidence,
                      e.signals_json, e.created_at
               FROM events e JOIN videos v ON v.id=e.video_id
               WHERE v.project_id=? ORDER BY e.video_id, e.timestamp, e.id""",
            (project_id,),
        ).fetchall()
    ]
    highlights = [
        {
            "id": str(row["id"]),
            "video_id": str(row["video_id"]),
            "start": row["start"],
            "end": row["end"],
            "category": row["category"],
            "status": row["status"],
            "tags": [tag.strip() for tag in str(row["tags"] or "").split(",") if tag.strip()],
            "notes": row["notes"],
            "confidence": row["confidence"],
            "approved": None if row["approved"] is None else bool(row["approved"]),
            "kills": _json_value(row["kills_json"], []),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        for row in db.execute(
            """SELECT h.id, h.video_id, h.start, h.end, h.category, h.status,
                      h.tags, h.notes, h.confidence, h.approved, h.kills_json,
                      h.created_at, h.updated_at
               FROM highlights h JOIN videos v ON v.id=h.video_id
               WHERE v.project_id=? ORDER BY h.video_id, h.start, h.id""",
            (project_id,),
        ).fetchall()
    ]
    return {
        "schema_version": 1,
        "project": {
            "id": str(project_id),
            "name": project_row["name"],
            "created_at": project_row["created_at"],
        },
        "videos": videos,
        "events": events,
        "highlights": highlights,
    }


def _viewer_endpoint(base_url: str, project_id: str) -> str:
    parsed = urlsplit(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Viewer URL must be an HTTP(S) base URL without credentials, query, or fragment.")
    base_path = parsed.path.rstrip("/")
    return f"{parsed.scheme}://{parsed.netloc}{base_path}/api/v1/sync/projects/{quote(project_id, safe='')}"


class ViewerSyncWorker:
    def __init__(self, database_path: str, interval_seconds: int = SYNC_INTERVAL_SECONDS) -> None:
        self.database_path = database_path
        self.interval_seconds = max(10, int(interval_seconds))
        self._stop = threading.Event()
        self._trigger = threading.Event()
        self._thread: threading.Thread | None = None
        self._sync_lock = threading.Lock()
        self._project_hashes: dict[str, str] = {}
        self._destination_fingerprint = ""
        self._state: dict[str, Any] = {
            "state": "idle",
            "enabled": False,
            "configured": False,
            "last_attempt_at": None,
            "last_success_at": None,
            "last_error": "",
            "projects_synced": 0,
            "videos_synced": 0,
            "highlights_synced": 0,
            "events_synced": 0,
        }
        self._state_lock = threading.Lock()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="precut-viewer-sync", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._trigger.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5)

    def request_sync(self) -> None:
        self._trigger.set()

    def status(self) -> dict[str, Any]:
        with self._state_lock:
            return dict(self._state)

    def sync_now(self) -> dict[str, Any]:
        with self._sync_lock:
            return self._sync_configured_projects()

    def _run(self) -> None:
        self._trigger.set()
        while not self._stop.is_set():
            self._trigger.wait(self.interval_seconds)
            self._trigger.clear()
            if self._stop.is_set():
                break
            try:
                with self._sync_lock:
                    self._sync_configured_projects()
            except Exception:
                LOG.exception("Precut Viewer sync cycle failed")

    def _set_state(self, **values: Any) -> None:
        with self._state_lock:
            self._state.update(values)

    def _sync_configured_projects(self) -> dict[str, Any]:
        self._set_state(state="syncing", last_attempt_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), last_error="")
        try:
            db = connect(self.database_path)
        except (OSError, sqlite3.Error):
            self._set_state(state="error", configured=False, last_error="PrecutTool database is unavailable.")
            return self.status()
        try:
            settings = get_app_settings(db)
            enabled = bool(settings.get("viewer_sync_enabled"))
            base_url = str(settings.get("viewer_sync_url") or "").strip().rstrip("/")
            token = str(settings.get("viewer_sync_token") or "").strip()
            media_root = str(settings.get("viewer_sync_media_root") or DEFAULT_MEDIA_ROOT).strip()
            if not enabled:
                self._set_state(state="disabled", enabled=False, configured=bool(base_url and token), last_error="")
                return self.status()
            if not base_url or not token:
                self._set_state(state="needs_configuration", enabled=True, configured=False, last_error="Viewer URL or sync token is missing.")
                return self.status()
            self._set_state(enabled=True, configured=True)
            fingerprint = hashlib.sha256((base_url + "\0" + token).encode("utf-8")).hexdigest()
            if fingerprint != self._destination_fingerprint:
                self._project_hashes.clear()
                self._destination_fingerprint = fingerprint
            projects = db.execute(
                "SELECT id, name, created_at FROM projects WHERE archived=0 ORDER BY id"
            ).fetchall()
            totals = {"projects_synced": 0, "videos_synced": 0, "highlights_synced": 0, "events_synced": 0}
            errors: list[str] = []
            for project in projects:
                project_id = str(project["id"])
                try:
                    payload = _snapshot(db, project, media_root)
                    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
                    digest = hashlib.sha256(encoded).hexdigest()
                    if self._project_hashes.get(project_id) == digest:
                        continue
                    endpoint = _viewer_endpoint(base_url, project_id)
                    request = Request(
                        endpoint,
                        data=encoded,
                        headers={
                            "Authorization": "Bearer " + token,
                            "Content-Type": "application/json; charset=utf-8",
                            "Accept": "application/json",
                            "User-Agent": "PrecutTool-ViewerSync/1",
                        },
                        method="POST",
                    )
                    with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
                        if not 200 <= response.status < 300:
                            raise RuntimeError(f"Viewer returned HTTP {response.status}.")
                        response.read(4096)
                    self._project_hashes[project_id] = digest
                    totals["projects_synced"] += 1
                    totals["videos_synced"] += len(payload["videos"])
                    totals["highlights_synced"] += len(payload["highlights"])
                    totals["events_synced"] += len(payload["events"])
                except HTTPError as exc:
                    errors.append(f"Project {project_id}: Viewer returned HTTP {exc.code}.")
                except URLError:
                    errors.append(f"Project {project_id}: Viewer could not be reached.")
                except (OSError, ValueError, RuntimeError, sqlite3.Error):
                    LOG.exception("Could not sync PrecutTool project %s to Viewer", project_id)
                    errors.append(f"Project {project_id}: snapshot could not be built or delivered.")
            if errors:
                self._set_state(state="partial" if totals["projects_synced"] else "error", last_error=" ".join(errors), **totals)
            else:
                self._set_state(
                    state="idle" if not totals["projects_synced"] else "success",
                    last_success_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    last_error="",
                    **totals,
                )
            return self.status()
        finally:
            db.close()
