from __future__ import annotations

import json
import io
import logging
import math
import os
import platform
import queue
import secrets
import shutil
import subprocess
import sqlite3
import tempfile
import threading
import time
import zipfile
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, Callable
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from ..config import (
    PROJECT_OUTPUT_DEFAULTS, PROJECT_RELATIVE_OUTPUTS, ROOT, project_effective_paths,
    project_export_paths, project_output_values_for_save, project_path, resolve_project_output,
)
from .export_assembly import AssemblyDraft, install_assembly_routes, manifest_signature, resolve_assembly, trim_assembly_clip
from .local_agent import MCP_MOUNT, MCP_PATH, build_local_agent
from .project_sources import move_sources
from .agent_operations import app_operation_dispatcher
from .layout_presets import install_layout_routes
from .. import __version__
from ..blockfront_matches import fetch_vuis_matches, find_match_candidates, unique_trusted_match_candidate
from ..clip_naming import format_clip_name
from ..backups import create_database_backup
from ..db import add_activity_log, add_highlight, apply_detection_proposal, connect, create_vegas_export_job, delete_highlight, delete_video_record, finish_vegas_export, get_app_settings, get_blockfront_match_sync, list_blockfront_matches, latest_detection_proposal, recent_activity_logs, recent_vegas_export_jobs, recover_detection_jobs, recover_interrupted_vegas_exports, replace_detected_highlights, replace_events, save_app_settings, save_detection_proposal, set_detection_job, set_review, set_video_match, set_vegas_export_target, set_video_review_status, update_blockfront_match_sync, upsert_blockfront_matches, upsert_video, validate_project_settings
from ..detection import DETECTOR_VERSION, DetectionCancelled, scan_video
from ..engagement import make_highlights
from ..export import export_master, export_vegas
from ..final_renders import list_final_renders, scan_final_renders
from ..statistics import project_statistics
from ..viewer_sync import ViewerSyncWorker
from ..thumbnails import source_thumbnail
from ..ffmpeg import VIDEO_EXTENSIONS, iter_videos
from ..ingest import backfill_recording_times, file_hash, media_info
from ..media_delete import assert_video_delete_allowed, send_to_recycle_bin
from ..vegas_prepare import prepare_vegas_media
from ..vegas_bridge import default_veg_output_path, launch_vegas_bridge


class AssemblyExportRequest(BaseModel):
    draft: AssemblyDraft
    plan_id: str = Field(pattern=r"^[a-f0-9]{64}$")


class ReviewUpdate(BaseModel):
    approved: bool | None = None
    start: float
    end: float
    category: str | None = None
    status: str | None = None
    tags: str | None = None
    notes: str | None = None


def _restore_busy_reasons(detections: dict[str, dict[str, Any]], active_exports: int) -> list[str]:
    active_detection_states = {"queued", "detecting", "cancelling"}
    reasons = []
    if any(job.get("state") in active_detection_states for job in detections.values()):
        reasons.append("Wait for detection work to finish before restoring the database.")
    if active_exports:
        reasons.append("Wait for VEGAS export work to finish before restoring the database.")
    return reasons


class HighlightCreate(BaseModel):
    source: str
    start: float
    end: float
    category: str = "HIGHLIGHT"
    status: str = "draft"
    tags: str = ""
    notes: str = ""


class VideoReviewUpdate(BaseModel):
    review_status: str


class ProjectUpdate(BaseModel):
    name: str
    input_dir: str = ""
    work_dir: str = ""
    export_dir: str = PROJECT_OUTPUT_DEFAULTS["export_dir"]
    vegas_json: str = PROJECT_OUTPUT_DEFAULTS["vegas_json"]
    file_filters: str = ".mp4, .mkv, .mov, .m4v"
    vegas_project_path: str = ""
    render_dirs: str = ""
    settings: dict[str, Any] | None = None


class ProjectScanRequest(BaseModel):
    input_folders: list[str] | None = None


class SettingsUpdate(BaseModel):
    settings: dict[str, Any]


class UIContextUpdate(BaseModel):
    context: dict[str, Any]


class VegasExportRequest(BaseModel):
    highlight_ids: list[int]
    preflight_token: str | None = None
    settings: dict[str, Any] | None = None


class ActivityLogCreate(BaseModel):
    message: str


class RelinkVideoRequest(BaseModel):
    path: str


class VideoMatchUpdate(BaseModel):
    match_id: str | None = None


def _public_app_settings(settings: dict[str, Any]) -> dict[str, Any]:
    """Keep API credentials in local storage, never in a settings response."""
    public = dict(settings)
    public["blockfront_api_key_configured"] = bool(public.get("blockfront_api_key"))
    public["blockfront_api_key"] = ""
    public["viewer_sync_token_configured"] = bool(public.get("viewer_sync_token"))
    public["viewer_sync_token"] = ""
    return public


def choose_folder() -> Path | None:
    if os.name != "nt":
        raise RuntimeError("Folder picker is only available on Windows.")

    script = """
Add-Type -AssemblyName System.Windows.Forms
$dialog = New-Object System.Windows.Forms.FolderBrowserDialog
$dialog.Description = 'Select folder'
$dialog.ShowNewFolderButton = $false
if ($dialog.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
    [Console]::Out.Write($dialog.SelectedPath)
}
"""
    try:
        completed = subprocess.run(
            ["powershell.exe", "-NoProfile", "-STA", "-Command", script],
            capture_output=True,
            text=True,
            timeout=300,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"Folder picker could not start: {exc}") from exc
    if completed.returncode:
        detail = completed.stderr.strip() or "Windows folder picker failed."
        raise RuntimeError(detail)
    selected = completed.stdout.strip()
    return Path(selected) if selected else None


def choose_video_file() -> Path | None:
    if os.name != "nt":
        raise RuntimeError("File picker is only available on Windows.")
    script = """
Add-Type -AssemblyName System.Windows.Forms
$dialog = New-Object System.Windows.Forms.OpenFileDialog
$dialog.Title = 'Select the moved source video'
$dialog.Filter = 'Video files|*.mp4;*.mov;*.mkv;*.m4v|All files|*.*'
$dialog.CheckFileExists = $true
if ($dialog.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
    [Console]::Out.Write($dialog.FileName)
}
"""
    try:
        completed = subprocess.run(
            ["powershell.exe", "-NoProfile", "-STA", "-Command", script],
            capture_output=True,
            text=True,
            timeout=300,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"Video file picker could not start: {exc}") from exc
    if completed.returncode:
        raise RuntimeError(completed.stderr.strip() or "Video file picker failed.")
    selected = completed.stdout.strip()
    return Path(selected) if selected else None


def browse_folder_payload() -> dict[str, str]:
    folder = choose_folder()
    return {"path": str(folder) if folder else ""}


def split_folder_lines(value: str | None) -> list[str]:
    return [line.strip() for line in str(value or "").splitlines() if line.strip()]


def clean_folder_list(values: list[str] | None) -> list[str]:
    folders: list[str] = []
    for value in values or []:
        folders.extend(split_folder_lines(value))
    return folders


def split_file_filters(value: str | None) -> set[str]:
    filters = {part.strip().lower() for part in (value or "").split(",") if part.strip()}
    return {item if item.startswith(".") else f".{item}" for item in filters}


def scan_path_key(path: Path, resolved_anchors: dict[str, Path] | None = None) -> str:
    """Canonical identity for mapped Windows drives and their UNC share paths."""
    resolved_anchors = resolved_anchors if resolved_anchors is not None else {}
    path = Path(os.path.abspath(path))
    if os.name == "nt" and path.drive and not path.drive.startswith("\\"):
        if path.anchor not in resolved_anchors:
            anchor = Path(path.anchor)
            try:
                resolved_anchors[path.anchor] = anchor.resolve()
            except OSError:
                resolved_anchors[path.anchor] = anchor
        path = resolved_anchors[path.anchor].joinpath(*path.parts[1:])
    return os.path.normcase(str(path))


def project_scan_sources(conn, config: dict, project_id: int, input_folders: list[str] | None = None) -> list[Path]:
    project = conn.execute("SELECT input_dir FROM projects WHERE id = ?", (project_id,)).fetchone()
    if not project:
        raise ValueError("Project not found")
    folders = clean_folder_list(input_folders) or split_folder_lines(project["input_dir"])
    # Preserve the legacy BlockFront source only for the original project.
    # Every later project must explicitly own its input folders.
    if not folders and project_id == 1:
        folders = clean_folder_list(config["paths"].get("sources", []))
    if not folders:
        raise ValueError("No input folders configured.")
    return [Path(folder) for folder in folders]


def video_source_roots(conn, config: dict, video_id: int) -> list[Path]:
    video = conn.execute("SELECT project_id FROM videos WHERE id = ?", (video_id,)).fetchone()
    if not video:
        raise ValueError("Video is not in the media library.")
    return project_scan_sources(conn, config, int(video["project_id"]))


def scan_project_media(
    conn, config: dict, project_id: int, input_folders: list[str] | None = None,
    *, on_queued: Callable[[int], None] | None = None,
) -> dict[str, Any]:
    ffprobe = Path(config["paths"]["ffprobe"])
    project = conn.execute("SELECT file_filters FROM projects WHERE id = ?", (project_id,)).fetchone()
    allowed_extensions = split_file_filters(project["file_filters"] if project else "")
    result: dict[str, Any] = {"seen": 0, "added": 0, "existing": 0, "missing_sources": 0, "deferred": 0, "failed": 0, "new_video_ids": []}
    resolved_anchors: dict[str, Path] = {}

    def path_key(path: Path) -> str:
        return scan_path_key(path, resolved_anchors)

    known_paths = set()
    known_by_name_size: dict[tuple[str, int], list[Path]] = {}
    for row in conn.execute("SELECT path, size_bytes FROM videos"):
        path = Path(row["path"])
        known_paths.add(path_key(path))
        known_by_name_size.setdefault((os.path.normcase(path.name), row["size_bytes"]), []).append(path)

    aliases = {
        row["path_key"]: (row["size_bytes"], row["mtime_ns"], row["ctime_ns"])
        for row in conn.execute(
            "SELECT a.path_key, a.size_bytes, a.mtime_ns, a.ctime_ns "
            "FROM video_scan_aliases a JOIN videos v ON v.id = a.video_id AND v.sha256 = a.sha256"
        )
    }
    inventory: dict[str, Path] = {}
    ignored_dirs = {name.lower() for name in config["paths"].get("ignore_dirs", [])}
    for source in project_scan_sources(conn, config, project_id, input_folders):
        if not source.exists():
            result["missing_sources"] += 1
            continue
        for video in iter_videos(source, ignore_dirs=ignored_dirs):
            if allowed_extensions and video.suffix.lower() not in allowed_extensions:
                continue
            inventory.setdefault(path_key(video), video)

    result["seen"] = len(inventory)
    for key, video in inventory.items():
        if key in known_paths:
            result["existing"] += 1
            continue
        try:
            before = video.stat()
            name_size = (os.path.normcase(video.name), before.st_size)
            if before.st_ino and any(
                same_file_at_path(before, path) for path in known_by_name_size.get(name_size, ())
            ):
                result["existing"] += 1
                continue
            cached = aliases.get(key)
            if cached and (before.st_size, before.st_mtime_ns, before.st_ctime_ns) == cached:
                result["existing"] += 1
                continue
            info = media_info(ffprobe, video)
            after = video.stat()
        except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError):
            result["failed"] += 1
            continue
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            result["deferred"] += 1
            continue
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT id, path FROM videos WHERE path = ? OR (sha256 = ? AND size_bytes = ?)",
                (info["path"], info["sha256"], info["size_bytes"]),
            ).fetchone()
            if existing:
                if existing["path"] != info["path"]:
                    conn.execute(
                        "INSERT OR REPLACE INTO video_scan_aliases "
                        "(path_key, video_id, sha256, size_bytes, mtime_ns, ctime_ns) VALUES (?, ?, ?, ?, ?, ?)",
                        (key, existing["id"], info["sha256"], after.st_size, after.st_mtime_ns, after.st_ctime_ns),
                    )
                result["existing"] += 1
                continue
            conn.execute("DELETE FROM video_scan_aliases WHERE path_key = ?", (key,))
            video_id = upsert_video(conn, {**info, "project_id": project_id}, commit=False)
            if on_queued is not None:
                set_detection_job(conn, video_id, "queued", commit=False)
        known_by_name_size.setdefault(name_size, []).append(Path(info["path"]))
        result["added"] += 1
        result["new_video_ids"].append(video_id)
        if on_queued is not None:
            on_queued(video_id)
    return result


def same_file_at_path(original: os.stat_result, candidate: Path) -> bool:
    try:
        return os.path.samestat(original, candidate.stat())
    except OSError:
        return False


def enqueue_detection_job(video_id: int, jobs: queue.Queue[int], states: dict[int, str], lock: threading.Lock, mode: str = "detect", modes: dict[int, str] | None = None, on_enqueue: Callable[[], None] | None = None) -> dict[str, int | bool]:
    """Queue one video once; repeated manual scans cannot duplicate active work."""
    with lock:
        state = states.get(video_id)
        if state in {"queued", "detecting", "cancelling"}:
            waiting = list(jobs.queue)
            return {"queued": False, "position": waiting.index(video_id) + 1 if state == "queued" and video_id in waiting else 0}
        position = jobs.qsize() + 1
        if on_enqueue is not None:
            on_enqueue()
        states[video_id] = "queued"
        if modes is not None:
            modes[video_id] = mode
        jobs.put(video_id)
        return {"queued": True, "position": position}


def detect_video_events(conn, config: dict, video_id: int, cancelled=None, process_started=None, diagnostic=None, proposal_only: bool = False) -> dict[str, Any]:
    from ..workflow_preferences import detection_config
    video = conn.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone()
    if not video:
        raise ValueError("Video not found")
    config = detection_config(conn, config, int(video["project_id"]))
    config = {**config, "_gpu_requested": get_app_settings(conn)["processing_gpu"]}
    events = scan_video(
        Path(video["path"]),
        int(video["id"]),
        config,
        float(video["duration"]),
        int(video["width"]),
        int(video["height"]),
        str(video["video_codec"]),
        cancelled=cancelled,
        process_started=process_started,
        diagnostic=diagnostic,
    )
    enabled = config["detection"]["enabled_events"]
    events = [event for event in events if event["event_type"] in enabled and float(event["confidence"]) >= config["detection"]["confidence_min"]]
    highlights = make_highlights(int(video["id"]), float(video["duration"]), events, config)
    settings = get_app_settings(conn)
    try:
        matched = json.loads(video["match_snapshot_json"] or "{}") if settings["blockfront_match_enabled"] else {}
    except (KeyError, TypeError, json.JSONDecodeError):
        matched = {}
    recording_time = str(video["recording_time_utc"] or "")
    local_time = None
    if recording_time:
        try:
            local_time = datetime.fromisoformat(recording_time.replace("Z", "+00:00")).astimezone()
        except ValueError:
            pass
    for index, clip in enumerate(highlights, start=1):
        event_types = list(dict.fromkeys(str(kill.get("type", "")) for kill in clip.get("kills", []) if kill.get("type")))
        clip["category"] = format_clip_name(settings["clip_name_pattern"], {
            "map": matched.get("map", ""), "game": matched.get("game", ""),
            "event_type": " + ".join(event_types) or clip.get("category", ""),
            "event_tags": clip.get("tags", ""),
            "date": local_time.strftime("%Y-%m-%d") if local_time else "",
            "time": local_time.strftime("%H-%M-%S") if local_time else "",
            "result": matched.get("result", ""), "video": Path(video["path"]).stem, "clip_number": index,
        })
    if proposal_only:
        proposal_id = save_detection_proposal(conn, int(video["id"]), DETECTOR_VERSION, events, highlights)
        return {"events": len(events), "clips": len(highlights), "proposal_id": proposal_id, "proposal_only": True}
    replace_events(conn, int(video["id"]), events)
    replace_detected_highlights(conn, int(video["id"]), highlights)
    export_master(conn, project_path(config, config["paths"]["export_json"]))
    return {"events": len(events), "clips": len(highlights)}


def next_project_name(conn) -> str:
    base = "New project"
    existing = {row["name"] for row in conn.execute("SELECT name FROM projects").fetchall()}
    if base not in existing:
        return base
    index = 2
    while f"{base} {index}" in existing:
        index += 1
    return f"{base} {index}"


def create_app(config: dict) -> FastAPI:
    app = FastAPI(title="PrecutTool")
    mcp_token = os.environ.get("PRECUTTOOL_MCP_TOKEN", "")
    desktop_token = os.environ.get("PRECUTTOOL_AUTH_TOKEN", "")
    if mcp_token:
        if config.get("review", {}).get("host") not in {"127.0.0.1", "::1", "localhost"}:
            raise ValueError("MCP requires a loopback review host")
        if not desktop_token or mcp_token == desktop_token or len(mcp_token) < 32 or not mcp_token.isascii() or not mcp_token.isprintable():
            raise ValueError("MCP requires a separate printable token with at least 32 characters and desktop authentication")
    templates = Jinja2Templates(directory=str(ROOT / "src" / "bf_highlight" / "review" / "templates"))
    app.mount("/static", StaticFiles(directory=str(ROOT / "src" / "bf_highlight" / "review" / "static")), name="static")
    db_path = project_path(config, config["paths"]["database"])
    staged_exports: dict[str, dict[str, Any]] = {}
    staged_export_lock = threading.Lock()

    @app.middleware("http")
    async def local_desktop_auth(request: Request, call_next):
        token = mcp_token if mcp_token and request.url.path == MCP_PATH else desktop_token
        if token and not secrets.compare_digest(request.headers.get("authorization", "").encode(), ("Bearer " + token).encode()):
            return JSONResponse({"detail": "Unauthorized"}, status_code=401)
        response = await call_next(request)
        if desktop_token:
            response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; media-src 'self' blob:; connect-src 'self'; object-src 'none'; frame-src 'none'; base-uri 'self'"
            response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    def conn():
        return connect(db_path)

    viewer_sync = ViewerSyncWorker(str(db_path))
    app.state.viewer_sync = viewer_sync

    @app.on_event("startup")
    def start_viewer_sync_worker():
        viewer_sync.start()

    @app.on_event("shutdown")
    def stop_viewer_sync_worker():
        viewer_sync.stop()

    layouts = install_layout_routes(app, conn)
    assemblies = install_assembly_routes(app, conn, lambda db: export_master(db, project_path(config, config['paths']['export_json'])))

    match_sync_lock = threading.Lock()

    def sync_blockfront_matches(db) -> dict[str, Any]:
        settings = get_app_settings(db)
        source = settings["blockfront_match_source_url"]

        def source_is_active():
            current = get_app_settings(db)
            return current["blockfront_match_enabled"] and current["blockfront_match_source_url"] == source

        if not source_is_active():
            raise HTTPException(409, "Match analysis is disabled.")
        try:
            cached = {match["match_id"]: match for match in list_blockfront_matches(db)}
            matches = fetch_vuis_matches(source, cached, source_is_active)
            if not source_is_active():
                raise HTTPException(409, "Match analysis was disabled or its source changed.")
            count = upsert_blockfront_matches(db, matches)
            update_blockfront_match_sync(db, "success", fetched_count=count)
            return {"ok": True, "fetched": count, "status": get_blockfront_match_sync(db)}
        except HTTPException:
            raise
        except Exception as exc:
            update_blockfront_match_sync(db, "failed", str(exc))
            return {"ok": False, "fetched": 0, "status": get_blockfront_match_sync(db)}

    def discard_staged_export(token: str) -> dict[str, Any] | None:
        with staged_export_lock:
            staged = staged_exports.pop(token, None)
        if staged:
            shutil.rmtree(staged["directory"], ignore_errors=True)
        return staged

    detection_jobs: queue.Queue[int] = queue.Queue()
    app.state.detection_jobs = detection_jobs
    detection_states: dict[int, str] = {}
    detection_errors: dict[int, str] = {}
    detection_cancellations: set[int] = set()
    detection_processes: dict[int, subprocess.Popen] = {}
    detection_modes: dict[int, str] = {}
    detection_state_lock = threading.Lock()
    detection_queue_running = threading.Event()
    detection_queue_running.set()
    detection_paused_video: int | None = None
    startup_db = conn()
    try:
        ffprobe = config.get("paths", {}).get("ffprobe")
        if ffprobe:
            backfill_recording_times(startup_db, Path(ffprobe))
            startup_db.commit()
        recover_interrupted_vegas_exports(startup_db)
        for job in recover_detection_jobs(startup_db):
            video_id = int(job["video_id"])
            detection_jobs.put(video_id)
            detection_states[video_id] = "queued"
            detection_modes[video_id] = str(job["mode"])
        for job in startup_db.execute("SELECT video_id, error FROM detection_jobs WHERE state='failed'"):
            video_id = int(job["video_id"])
            detection_states[video_id] = "failed"
            detection_errors[video_id] = str(job["error"] or "")
    finally:
        startup_db.close()
    detection_log_path = Path(config["_root"]) / "logs" / "detection.log"
    detection_log_path.parent.mkdir(parents=True, exist_ok=True)
    detection_logger = logging.getLogger(f"bf-highlight-detection-{db_path}")
    detection_logger.setLevel(logging.INFO)
    if not any(getattr(handler, "baseFilename", "") == str(detection_log_path) for handler in detection_logger.handlers):
        handler = logging.FileHandler(detection_log_path, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        detection_logger.addHandler(handler)

    def video_name(video_id: int) -> str:
        db = conn()
        try:
            row = db.execute("SELECT path FROM videos WHERE id = ?", (video_id,)).fetchone()
            return Path(row["path"]).name if row else f"video #{video_id}"
        finally:
            db.close()

    def log_detection(message: str) -> None:
        db = conn()
        try:
            add_activity_log(db, message)
        finally:
            db.close()

    def detection_snapshot() -> dict[str, dict[str, int | str]]:
        with detection_state_lock:
            waiting = [video_id for video_id in detection_jobs.queue if detection_states.get(video_id) == "queued"]
            if detection_paused_video is not None and detection_paused_video not in waiting:
                waiting.insert(0, detection_paused_video)
            return {
                str(video_id): {
                    "state": state,
                    "position": waiting.index(video_id) + 1 if state == "queued" and video_id in waiting else 0,
                    "error": detection_errors.get(video_id, ""),
                }
                for video_id, state in detection_states.items()
            }

    def register_detection_process(video_id: int, process: subprocess.Popen) -> None:
        with detection_state_lock:
            detection_processes[video_id] = process
            if video_id in detection_cancellations and process.poll() is None:
                process.terminate()

    calibration_attempts: dict[str, float] = {}
    processing_state: dict[str, Any] = {"state": "idle", "reason": "No workload calibrated in this session."}

    @app.get("/api/processing/status")
    def processing_status():
        from ..processing_profile import display_adapter_inventory
        return {**processing_state, "display_adapters": display_adapter_inventory()}

    def calibrate_after_detection(db, video_id: int) -> None:
        if os.name != "nt" or not detection_jobs.empty() or not detection_queue_running.is_set():
            return
        from ..processing_profile import _workload_key, gpu_fingerprint, load_processing_profile, persist_cpu_calibration
        from ..processing_benchmark import benchmark_processing
        from ..workflow_preferences import detection_config

        if not get_app_settings(db)["processing_gpu"]:
            return
        video = db.execute("SELECT * FROM videos WHERE id=?", (video_id,)).fetchone()
        event = db.execute("SELECT timestamp FROM events WHERE video_id=? ORDER BY timestamp LIMIT 1", (video_id,)).fetchone()
        if not video or not event or (video["duration"] or 0) < 8:
            return
        cfg = detection_config(db, config, int(video["project_id"]))
        codec, width, height = video["video_codec"], video["width"], video["height"]
        key = _workload_key(cfg, codec, width, height)
        existing = load_processing_profile(cfg, codec, width, height)
        if existing and existing.get("gpu_checked") and existing.get("gpu_fingerprint") == gpu_fingerprint():
            return
        previous = calibration_attempts.get(key)
        if previous is not None and time.monotonic() - previous < 1800:
            return
        calibration_attempts[key] = time.monotonic()
        seconds = min(12, float(video["duration"]))
        start = min(max(0, float(event["timestamp"]) - seconds / 2), float(video["duration"]) - seconds)
        processing_state.update(state="calibrating", reason="Comparing verified decode candidates.")
        try:
            report = benchmark_processing(
                cfg, Path(video["path"]), start=start, seconds=seconds,
                cancelled=lambda: not detection_jobs.empty() or not detection_queue_running.is_set(),
            )
            saved = persist_cpu_calibration(cfg, report, include_gpu=True)
            reason = report["recommendation"]["reason"] if saved else "No repeatable event-equivalent benchmark result."
            processing_state.update(state="ready" if saved else "inconclusive", reason=reason)
        except DetectionCancelled:
            calibration_attempts.pop(key, None)
            processing_state.update(state="idle", reason="Calibration yielded to pending detection.")
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            processing_state.update(state="inconclusive", reason=f"Calibration unavailable ({type(error).__name__}).")
            detection_logger.warning("optional decoder calibration failed: %s", type(error).__name__)

    def run_detection_queue() -> None:
        nonlocal detection_paused_video
        while True:
            detection_queue_running.wait()
            video_id = detection_jobs.get()
            name = video_name(video_id)
            with detection_state_lock:
                paused_item = not detection_queue_running.is_set()
                if paused_item:
                    detection_paused_video = video_id
                else:
                    detection_states[video_id] = "detecting"
                    detection_errors.pop(video_id, None)
                    mode = detection_modes.pop(video_id, "detect")
            if paused_item:
                while True:
                    detection_queue_running.wait()
                    with detection_state_lock:
                        if not detection_queue_running.is_set():
                            continue
                        detection_paused_video = None
                        detection_states[video_id] = "detecting"
                        detection_errors.pop(video_id, None)
                        mode = detection_modes.pop(video_id, "detect")
                        break
            with detection_state_lock:
                if video_id in detection_cancellations:
                    detection_cancellations.discard(video_id)
                    detection_states.pop(video_id, None)
                    detection_jobs.task_done()
                    log_detection(f"Detection removed from queue: {name}")
                    detection_logger.info("queue skip video_id=%s name=%s reason=cancelled", video_id, name)
                    continue
            log_detection(f"Detection started: {name}")
            detection_logger.info("scan start video_id=%s name=%s", video_id, name)
            db = conn()
            try:
                if mode == "detect" and db.execute(
                    "SELECT 1 FROM events WHERE video_id = ? LIMIT 1", (video_id,)
                ).fetchone():
                    set_detection_job(db, video_id, "complete", mode)
                    with detection_state_lock:
                        detection_states.pop(video_id, None)
                    continue
                set_detection_job(db, video_id, "detecting", mode)
                video = db.execute("SELECT duration, width, height, video_codec, recording_time_utc, recording_time_source, blockfront_match_id FROM videos WHERE id = ?", (video_id,)).fetchone()
                settings = get_app_settings(db)
                if video and settings["blockfront_match_enabled"]:
                    candidates = find_match_candidates(
                        list_blockfront_matches(db), video["recording_time_utc"], float(video["duration"]),
                        settings["match_padding_before_seconds"], settings["match_padding_after_seconds"], video["recording_time_source"],
                    )
                    trusted_candidate = unique_trusted_match_candidate(candidates, video["recording_time_source"])
                    if trusted_candidate and not video["blockfront_match_id"]:
                        set_video_match(db, video_id, trusted_candidate)
                if video:
                    detection_logger.info("scan media video_id=%s duration=%.3f resolution=%sx%s codec=%s", video_id, video["duration"], video["width"], video["height"], video["video_codec"])
                result = detect_video_events(
                    db,
                    config,
                    video_id,
                    cancelled=lambda: video_id in detection_cancellations,
                    process_started=lambda process: register_detection_process(video_id, process),
                    diagnostic=lambda message: detection_logger.info("scan video_id=%s %s", video_id, message),
                    proposal_only=(mode == "proposal"),
                )
                with detection_state_lock:
                    detection_states[video_id] = "proposal_ready" if result.get("proposal_only") else "complete"
                    detection_errors.pop(video_id, None)
                set_detection_job(db, video_id, detection_states[video_id], mode)
                suffix = " proposal" if result.get("proposal_only") else " draft clips"
                log_detection(f"Detection complete: {name} | {result['events']} events, {result['clips']}{suffix}")
                detection_logger.info("scan complete video_id=%s events=%s clips=%s", video_id, result["events"], result["clips"])
                if result["events"] and mode == "detect":
                    try:
                        calibrate_after_detection(db, video_id)
                    except (OSError, ValueError, RuntimeError, KeyError) as error:
                        detection_logger.warning("optional decoder calibration unavailable: %s", type(error).__name__)
            except DetectionCancelled:
                with detection_state_lock:
                    detection_cancellations.discard(video_id)
                    detection_states.pop(video_id, None)
                set_detection_job(db, video_id, "cancelled", mode)
                log_detection(f"Detection cancelled: {name}")
                detection_logger.info("scan cancelled video_id=%s name=%s", video_id, name)
            except Exception as exc:
                with detection_state_lock:
                    detection_states[video_id] = "failed"
                    detection_errors[video_id] = str(exc)[:2000]
                set_detection_job(db, video_id, "failed", mode, str(exc))
                log_detection(f"Detection failed: {name} | {exc}")
                detection_logger.exception("scan failed video_id=%s name=%s", video_id, name)
            finally:
                with detection_state_lock:
                    detection_processes.pop(video_id, None)
                db.close()
                detection_jobs.task_done()

    threading.Thread(target=run_detection_queue, name="bf-detection-queue", daemon=True).start()

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        return templates.TemplateResponse(request=request, name="index.html", context={})

    @app.get("/api/projects")
    def projects():
        db = conn()
        try:
            rows = db.execute(
                """
                SELECT p.*,
                       COUNT(DISTINCT v.id) AS video_count,
                       COUNT(h.id) AS clip_count,
                       COALESCE(SUM(CASE WHEN h.status = 'selected' THEN h.end - h.start ELSE 0 END), 0) AS selected_seconds,
                       SUM(CASE WHEN v.review_status = 'done' THEN 1 ELSE 0 END) AS done_videos
                FROM projects p
                LEFT JOIN videos v ON v.project_id = p.id
                LEFT JOIN highlights h ON h.video_id = v.id
                WHERE p.archived = 0
                GROUP BY p.id
                ORDER BY p.name
                """
            ).fetchall()
            return [
                {
                    "id": row["id"],
                    "name": row["name"],
                    "input_dir": row["input_dir"],
                    "work_dir": row["work_dir"],
                    "export_dir": row["export_dir"],
                    "vegas_json": row["vegas_json"],
                    "file_filters": row["file_filters"],
                    "vegas_project_path": row["vegas_project_path"],
                    "render_dirs": row["render_dirs"],
                    "effective_paths": project_effective_paths(config, row),
                    "settings": {key: value for key, value in json.loads(row["settings_json"] or "{}").items()
                                 if key != PROJECT_RELATIVE_OUTPUTS},
                    "video_count": row["video_count"],
                    "clip_count": row["clip_count"],
                    "selected_seconds": row["selected_seconds"],
                    "done_videos": row["done_videos"] or 0,
                }
                for row in rows
            ]
        finally:
            db.close()

    @app.get("/api/activity")
    def activity():
        db = conn()
        try:
            return [dict(row) for row in recent_activity_logs(db)]
        finally:
            db.close()

    @app.get("/api/detections")
    def detections():
        return detection_snapshot()

    @app.get("/api/detections/status")
    def detection_queue_status():
        snapshot = detection_snapshot()
        return {
            "paused": not detection_queue_running.is_set(),
            "queued": sum(1 for row in snapshot.values() if row["state"] == "queued"),
            "active": sum(1 for row in snapshot.values() if row["state"] in {"detecting", "cancelling"}),
        }

    def restore_preflight_result() -> dict[str, Any]:
        db = conn()
        try:
            active_exports = int(
                db.execute("SELECT COUNT(*) FROM vegas_export_jobs WHERE state = 'started'").fetchone()[0]
            )
        finally:
            db.close()
        reasons = _restore_busy_reasons(detection_snapshot(), active_exports)
        return {"ready": not reasons, "reasons": reasons}

    @app.get("/api/system/restore-preflight")
    def database_restore_preflight():
        return restore_preflight_result()

    @app.post("/api/system/shutdown-for-restore")
    def shutdown_for_database_restore(background_tasks: BackgroundTasks):
        shutdown_callback = getattr(app.state, "shutdown_callback", None)
        if shutdown_callback is None:
            raise HTTPException(status_code=503, detail="The desktop shell cannot safely restart the database service.")
        preflight = restore_preflight_result()
        if not preflight["ready"]:
            return JSONResponse(preflight, status_code=409)
        background_tasks.add_task(shutdown_callback)
        return {"shutting_down": True}

    @app.post("/api/detections/pause")
    def pause_detection_queue():
        with detection_state_lock:
            detection_queue_running.clear()
        return {"paused": True}

    @app.post("/api/detections/resume")
    def resume_detection_queue():
        with detection_state_lock:
            detection_queue_running.set()
        return {"paused": False}

    @app.get("/api/viewer-sync")
    def viewer_sync_status():
        return viewer_sync.status()

    @app.post("/api/viewer-sync")
    def trigger_viewer_sync():
        result = viewer_sync.sync_now()
        if not result.get("configured") or not result.get("enabled"):
            raise HTTPException(status_code=409, detail="Viewer sync is disabled or not configured.")
        return result

    @app.get("/api/settings")
    def read_settings():
        db = conn()
        try:
            return _public_app_settings(get_app_settings(db))
        finally:
            db.close()

    @app.post("/api/settings")
    def update_settings(update: SettingsUpdate):
        submitted = dict(update.settings)
        clear_api_key = submitted.pop("blockfront_clear_api_key", False)
        clear_viewer_token = submitted.pop("viewer_sync_clear_token", False)
        submitted.pop("blockfront_api_key_configured", None)
        submitted.pop("viewer_sync_token_configured", None)
        if not isinstance(clear_api_key, bool) or not isinstance(clear_viewer_token, bool):
            raise HTTPException(status_code=400, detail="Secret clear flags must be boolean")
        if clear_api_key:
            submitted["blockfront_api_key"] = ""
        elif "blockfront_api_key" in submitted and not str(submitted["blockfront_api_key"]).strip():
            submitted.pop("blockfront_api_key")
        if clear_viewer_token:
            submitted["viewer_sync_token"] = ""
        elif "viewer_sync_token" in submitted and not str(submitted["viewer_sync_token"]).strip():
            submitted.pop("viewer_sync_token")
        db = conn()
        try:
            settings = save_app_settings(db, submitted)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            db.close()
        return _public_app_settings(settings)

    @app.get("/api/ui-context")
    def read_ui_context():
        db = conn()
        try:
            row = db.execute("SELECT value_json FROM app_settings WHERE key='desktop_ui_context'").fetchone()
            if row is None:
                return {}
            try:
                context = json.loads(row["value_json"])
                return context if isinstance(context, dict) else {}
            except json.JSONDecodeError:
                return {}
        finally:
            db.close()

    @app.post("/api/ui-context")
    def write_ui_context(update: UIContextUpdate):
        context = update.context
        if not isinstance(context.get("projects", {}), dict) or context.get("workspace", "review") not in {"review", "projects", "export", "settings"}:
            raise HTTPException(status_code=422, detail="Invalid desktop review context.")
        if any(not isinstance(project, dict) or not isinstance(project.get("videos", {}), dict) for project in context.get("projects", {}).values()):
            raise HTTPException(status_code=422, detail="Invalid per-project review context.")
        try:
            serialized = json.dumps(context, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail="Invalid desktop review context.") from exc
        if len(serialized.encode("utf-8")) > 2_000_000:
            raise HTTPException(status_code=422, detail="Desktop review context is too large.")
        db = conn()
        try:
            db.execute("INSERT INTO app_settings(key,value_json) VALUES('desktop_ui_context',?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,updated_at=CURRENT_TIMESTAMP", (serialized,))
            db.commit()
            return {"ok": True}
        finally:
            db.close()

    @app.get("/api/matches/status")
    def blockfront_match_status():
        db = conn()
        try:
            return get_blockfront_match_sync(db) if get_app_settings(db)["blockfront_match_enabled"] else {"state": "disabled"}
        finally:
            db.close()

    @app.get("/api/matches")
    def archived_matches():
        db = conn()
        try:
            return list_blockfront_matches(db) if get_app_settings(db)["blockfront_match_enabled"] else []
        finally:
            db.close()

    @app.post("/api/matches/sync")
    def sync_matches():
        db = conn()
        try:
            with match_sync_lock:
                result = sync_blockfront_matches(db)
            return JSONResponse(result, status_code=200 if result["ok"] else 502)
        finally:
            db.close()

    @app.post("/api/projects/{project_id}/activate")
    def activate_project(project_id: int):
        db = conn()
        try:
            project = db.execute("SELECT id FROM projects WHERE id = ? AND archived = 0", (project_id,)).fetchone()
            if not project:
                raise HTTPException(status_code=404, detail="Project not found")
            settings = save_app_settings(db, {"last_active_project_id": project_id})
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            db.close()
        return {"ok": True, "last_active_project_id": settings["last_active_project_id"]}

    @app.get("/api/diagnostics")
    def diagnostics():
        db = conn()
        try:
            integrity = db.execute("PRAGMA quick_check").fetchone()[0]
        finally:
            db.close()
        ffmpeg = str(config.get("paths", {}).get("ffmpeg", ""))
        ffprobe = str(config.get("paths", {}).get("ffprobe", ""))
        vegas = shutil.which("vegas210.exe") or str(Path(r"C:\Program Files\VEGAS\VEGAS Pro 21.0\vegas210.exe"))
        return {
            "product": "PrecutTool",
            "version": os.environ.get("PRECUTTOOL_VERSION", __version__),
            "python": platform.python_version(),
            "platform": platform.platform(),
            "ffmpeg_available": (Path(ffmpeg).is_file() or bool(shutil.which(ffmpeg))) if ffmpeg else bool(shutil.which("ffmpeg")),
            "ffprobe_available": (Path(ffprobe).is_file() or bool(shutil.which(ffprobe))) if ffprobe else bool(shutil.which("ffprobe")),
            "vegas_available": Path(vegas).is_file(),
            "database_integrity": integrity,
            "queue": detection_snapshot(),
        }

    @app.get("/api/system/third-party-notices")
    def download_third_party_notices():
        root = Path(os.environ.get("PRECUTTOOL_LICENSE_ROOT", ROOT)).resolve()
        executable_root = Path(os.environ.get("PRECUTTOOL_EXECUTABLE_ROOT", root)).resolve()
        if (root / "server" / "_internal").is_dir():
            sources = [
                (root / "server" / "_internal", "python"),
                (root / "ffmpeg", "ffmpeg"),
                (root / "licenses" / "yaml", "node/yaml"),
                (executable_root, "electron"),
            ]
        else:
            sources = [
                (root / "dist" / "PrecutToolServer" / "_internal", "python"),
                (root / "dist" / "ffmpeg", "ffmpeg"),
                (root / "node_modules" / "yaml", "node/yaml"),
                (root / "node_modules" / "electron", "electron"),
                (root / "node_modules" / "electron" / "dist", "electron"),
            ]
        bundle = io.BytesIO()
        added: set[str] = set()
        with zipfile.ZipFile(bundle, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for directory, prefix in sources:
                if not directory.is_dir():
                    continue
                paths = directory.iterdir() if prefix == "electron" else directory.rglob("*")
                for path in sorted(paths):
                    if not path.is_file():
                        continue
                    basename = path.name.lower()
                    if not any(token in basename for token in ("license", "licence", "copying", "notice", "thirdparty")):
                        continue
                    relative = path.relative_to(directory).as_posix()
                    arcname = f"{prefix}/{relative}"
                    if arcname in added:
                        continue
                    archive.write(path, arcname)
                    added.add(arcname)
            if not added:
                raise HTTPException(status_code=503, detail="Bundled third-party license files are not available.")
            archive.writestr(
                "README.txt",
                "Third-party license and notice files shipped with PrecutTool.\n"
                "The matching FFmpeg source offer is distributed beside the Windows release assets.\n",
            )
        return Response(
            content=bundle.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="PrecutTool-third-party-notices.zip"'},
        )

    @app.post("/api/system/diagnostics-bundle")
    def download_diagnostics_bundle():
        snapshot = diagnostics()
        queue_summary: dict[str, int] = {}
        for job in snapshot.pop("queue").values():
            state = str(job["state"])
            queue_summary[state] = queue_summary.get(state, 0) + 1
        report = {
            "product": snapshot["product"],
            "version": snapshot["version"],
            "python": snapshot["python"],
            "platform": snapshot["platform"],
            "ffmpeg_available": snapshot["ffmpeg_available"],
            "ffprobe_available": snapshot["ffprobe_available"],
            "vegas_available": snapshot["vegas_available"],
            "database_integrity": snapshot["database_integrity"],
            "queue_counts": queue_summary,
        }
        bundle = io.BytesIO()
        with zipfile.ZipFile(bundle, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("diagnostics.json", json.dumps(report, indent=2, sort_keys=True) + "\n")
            archive.writestr(
                "README.txt",
                "This redacted PrecutTool diagnostics bundle contains application and runtime health only.\n"
                "It excludes project names, media paths, video IDs, raw logs, and detection error text.\n",
            )
        return Response(
            content=bundle.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="PrecutTool-diagnostics.zip"'},
        )

    @app.post("/api/system/database-backup")
    def download_database_backup():
        database_path = Path(config.get("paths", {}).get("database", ""))
        backup_path = database_path.parent / "backups"
        try:
            destination = create_database_backup(database_path, backup_path)
        except (OSError, sqlite3.DatabaseError) as exc:
            raise HTTPException(status_code=500, detail=f"Database backup failed: {exc}") from exc
        return FileResponse(destination, media_type="application/vnd.sqlite3", filename=destination.name)

    @app.post("/api/activity")
    def add_activity(entry: ActivityLogCreate):
        db = conn()
        try:
            add_activity_log(db, entry.message)
        finally:
            db.close()
        return JSONResponse({"ok": True})

    @app.post("/api/system/browse-folder")
    def browse_folder():
        try:
            return JSONResponse(browse_folder_payload())
        except RuntimeError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/system/browse-video")
    def browse_video():
        try:
            selected = choose_video_file()
            return JSONResponse({"path": str(selected) if selected else ""})
        except RuntimeError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/projects")
    def create_project():
        db = conn()
        try:
            name = next_project_name(db)
            cursor = db.execute(
                "INSERT INTO projects(name, export_dir, vegas_json, settings_json) VALUES(?, ?, ?, ?)",
                (name, PROJECT_OUTPUT_DEFAULTS["export_dir"], PROJECT_OUTPUT_DEFAULTS["vegas_json"],
                 json.dumps({PROJECT_RELATIVE_OUTPUTS: True})),
            )
            project_id = int(cursor.lastrowid)
            db.commit()
            return JSONResponse({"ok": True, "id": project_id, "name": name})
        finally:
            db.close()

    @app.post("/api/projects/{project_id}")
    def update_project(project_id: int, update: ProjectUpdate):
        db = conn()
        try:
            name = update.name.strip()
            if not name:
                raise HTTPException(status_code=400, detail="Project name is required.")
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
            if existing is None:
                raise HTTPException(status_code=404, detail="Project not found")
            updates = update.model_dump(exclude_unset=True)
            paths = project_output_values_for_save(config, existing, {
                field: updates[field] for field in PROJECT_OUTPUT_DEFAULTS if field in updates
            })
            try:
                profiles = json.loads(existing["settings_json"] or "{}")
                if update.settings is not None:
                    incoming = validate_project_settings(update.settings)
                    for key in ("detector_profile", "export_profile"):
                        if key in profiles and key not in incoming:
                            incoming[key] = profiles[key]
                    profiles = incoming
                profiles[PROJECT_RELATIVE_OUTPUTS] = True
                settings_json = json.dumps(profiles)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            cursor = db.execute(
                """
                UPDATE projects
                SET name = ?, input_dir = ?, work_dir = ?, export_dir = ?, vegas_json = ?, file_filters = ?, vegas_project_path = ?, render_dirs = ?, settings_json = ?
                WHERE id = ?
                """,
                (
                    name,
                    updates.get("input_dir", existing["input_dir"]).strip(),
                    updates.get("work_dir", existing["work_dir"]).strip(),
                    paths["export_dir"],
                    paths["vegas_json"],
                    updates.get("file_filters", existing["file_filters"]).strip() or ".mp4, .mkv, .mov, .m4v",
                    paths["vegas_project_path"],
                    paths["render_dirs"],
                    settings_json,
                    project_id,
                ),
            )
            db.commit()
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=400, detail="Project name already exists.") from exc
        finally:
            db.close()
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Project not found")
        return JSONResponse({"ok": True})

    @app.post("/api/projects/{project_id}/archive")
    def archive_project(project_id: int):
        if project_id == 1:
            raise HTTPException(status_code=400, detail="Default project cannot be archived.")
        db = conn()
        try:
            cursor = db.execute("UPDATE projects SET archived = 1 WHERE id = ?", (project_id,))
            db.commit()
        finally:
            db.close()
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Project not found")
        return JSONResponse({"ok": True})

    @app.delete("/api/projects/{project_id}")
    def delete_project(project_id: int):
        if project_id == 1:
            raise HTTPException(status_code=400, detail="Default project cannot be deleted.")
        db = conn()
        try:
            video_count = db.execute("SELECT COUNT(*) AS count FROM videos WHERE project_id = ?", (project_id,)).fetchone()["count"]
            if video_count:
                raise HTTPException(status_code=400, detail="Project has videos. Delete or move videos before deleting the project.")
            cursor = db.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            db.commit()
        finally:
            db.close()
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Project not found")
        return JSONResponse({"ok": True})

    @app.post("/api/projects/{project_id}/scan")
    def scan_project(project_id: int, request: ProjectScanRequest):
        db = conn()
        try:
            settings = get_app_settings(db)
            queued = 0

            def queue_imported_video(video_id: int) -> None:
                nonlocal queued
                job = enqueue_detection_job(
                    video_id, detection_jobs, detection_states, detection_state_lock, modes=detection_modes,
                )
                if job["queued"]:
                    queued += 1

            try:
                result = scan_project_media(
                    db, config, project_id, request.input_folders,
                    on_queued=queue_imported_video if settings["auto_detect_on_scan"] else None,
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            except Exception as exc:
                raise HTTPException(status_code=500, detail=str(exc)) from exc
            result.pop("new_video_ids")
            if result["added"]:
                export_master(db, project_path(config, config["paths"]["export_json"]))
            return JSONResponse({"ok": True, **result, "detection_queued": queued})
        finally:
            db.close()

    @app.get("/api/projects/{project_id}/final-renders")
    def project_final_renders(project_id: int):
        db = conn()
        try:
            if not db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone():
                raise HTTPException(status_code=404, detail="Project not found")
            return list_final_renders(db, project_id)
        finally:
            db.close()

    @app.get("/api/projects/{project_id}/statistics")
    def project_statistics_api(project_id: int):
        db = conn()
        try:
            return project_statistics(db, project_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        finally:
            db.close()

    @app.post("/api/projects/{project_id}/final-renders/refresh")
    def refresh_project_final_renders(project_id: int):
        db = conn()
        try:
            global_settings = get_app_settings(db)
            project = db.execute("SELECT settings_json FROM projects WHERE id=?", (project_id,)).fetchone()
            if not project:
                raise ValueError("Project not found")
            overrides = json.loads(project["settings_json"] or "{}")
            render_config = {**config, "final_renders": {
                "stability_seconds": overrides.get("final_render_stability_seconds", global_settings["final_render_stability_seconds"]),
                "max_depth": overrides.get("final_render_max_depth", global_settings["final_render_max_depth"]),
            }}
            result = scan_final_renders(db, render_config, project_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        finally:
            db.close()
        return JSONResponse({"ok": True, **result})

    @app.post("/api/final-renders/{render_id}/state")
    def set_final_render_state(render_id: int, state: str):
        if state not in {"confirmed", "rejected"}:
            raise HTTPException(status_code=400, detail="State must be confirmed or rejected.")
        db = conn()
        try:
            cursor = db.execute("UPDATE final_renders SET state=? WHERE id=? AND state IN ('candidate', 'confirmed', 'rejected')", (state, render_id))
            db.commit()
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Final render candidate not found.")
        finally:
            db.close()
        return JSONResponse({"ok": True, "state": state})

    @app.get("/final-renders/{render_id}/media")
    def final_render_media(render_id: int):
        db = conn()
        try:
            row = db.execute("SELECT path, state FROM final_renders WHERE id=?", (render_id,)).fetchone()
            if not row or row["state"] not in {"candidate", "confirmed"}:
                raise HTTPException(status_code=404, detail="Final render is unavailable.")
            path = Path(row["path"])
            if not path.is_file():
                raise HTTPException(status_code=404, detail="Final render file is missing.")
            return FileResponse(path)
        finally:
            db.close()

    @app.get("/api/projects/{project_id}/export/history")
    def vegas_export_history(project_id: int):
        db = conn()
        try:
            jobs = recent_vegas_export_jobs(db, project_id)
            return [
                {
                    "id": int(job["id"]),
                    "project_name": job["project_name"],
                    "clip_ids": json.loads(job["clip_ids_json"]),
                    "manifest": json.loads(job["manifest_json"]),
                    "veg_path": job["veg_path"],
                    "state": job["state"],
                    "error": job["error"],
                    "created_at": job["created_at"],
                    "completed_at": job["completed_at"],
                }
                for job in jobs
            ]
        finally:
            db.close()

    @app.post("/api/projects/{project_id}/export/preflight")
    def preflight_project_for_vegas(project_id: int, request: VegasExportRequest):
        highlight_ids = sorted({clip_id for clip_id in request.highlight_ids if clip_id > 0})
        if not highlight_ids:
            raise HTTPException(status_code=400, detail="Select at least one clip to export.")
        db = conn()
        try:
            project = db.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
            if not project:
                raise HTTPException(status_code=404, detail="Project not found.")
            try:
                requested_settings = validate_project_settings(request.settings or {})
                if set(requested_settings) - {"vegas_width", "vegas_height", "vegas_fps"}:
                    raise ValueError("Batch overrides support VEGAS width, height, and frame rate only.")
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            global_settings = get_app_settings(db)
            project_settings = json.loads(project["settings_json"] or "{}")
            effective_settings = {
                key: requested_settings.get(key, project_settings.get(key, global_settings[key]))
                for key in ("vegas_width", "vegas_height", "vegas_fps")
            }
            effective_settings["slow_motion_high_fps"] = global_settings["slow_motion_high_fps"]
            from ..workflow_preferences import effective_export, export_base_name
            export_profile = effective_export(db, project_id)
            base_name = export_base_name(export_profile, project["name"] or "Vegas_Project")
            if export_profile["marker_labels"]:
                effective_settings["marker_labels"] = export_profile["marker_labels"]
            placeholders = ", ".join("?" for _ in highlight_ids)
            rows = db.execute(
                f"""SELECT h.id, h.start, h.end, h.category, v.path
                    FROM highlights h JOIN videos v ON v.id=h.video_id
                    WHERE v.project_id=? AND h.id IN ({placeholders})""",
                (project_id, *highlight_ids),
            ).fetchall()
            if {int(row["id"]) for row in rows} != set(highlight_ids):
                raise HTTPException(status_code=400, detail="One or more selected clips are not in this project.")
            next_job_id = int(db.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM vegas_export_jobs").fetchone()[0])
            output_paths = project_export_paths(config, project)
            base_target = default_veg_output_path(Path(config["_root"]), base_name, output_paths["export_dir"])
            veg_path = base_target.with_name(f"{base_target.stem}_export_{next_job_id}.veg")
            issues = []
            for row in rows:
                clip_id = int(row["id"])
                source = Path(row["path"])
                if not source.is_file():
                    issues.append({"clip_id": clip_id, "reason": "missing_source", "message": "Source media is missing."})
                elif float(row["end"]) <= float(row["start"]):
                    issues.append({"clip_id": clip_id, "reason": "invalid_range", "message": "Clip end must be after its start."})
            if veg_path.exists():
                issues.append({"clip_id": None, "reason": "target_collision", "message": "The VEGAS project target already exists; the existing file was left untouched."})
            if issues:
                return JSONResponse({"ok": False, "clip_ids": highlight_ids, "valid_ids": [int(row["id"]) for row in rows if all(issue["clip_id"] != int(row["id"]) for issue in issues)], "veg_path": str(veg_path), "issues": issues})
            directory = Path(tempfile.mkdtemp(prefix="precuttool-export-preflight-"))
            manifest_path = directory / "vegas.json"
            try:
                count = export_vegas(db, manifest_path, project_id=project_id, highlight_ids=highlight_ids, project_settings=effective_settings)
                if count != len(highlight_ids):
                    raise RuntimeError("The selected clips changed during preflight. Refresh the clip list and try again.")
                prepared_path = prepare_vegas_media(Path(config["paths"]["ffmpeg"]), manifest_path, directory / "media")
            except Exception as exc:
                shutil.rmtree(directory, ignore_errors=True)
                failed = []
                for clip_id in highlight_ids:
                    isolated = Path(tempfile.mkdtemp(prefix="precuttool-export-clip-check-"))
                    try:
                        isolated_manifest = isolated / "vegas.json"
                        if export_vegas(db, isolated_manifest, project_id=project_id, highlight_ids=[clip_id], project_settings=effective_settings) != 1:
                            continue
                        prepare_vegas_media(Path(config["paths"]["ffmpeg"]), isolated_manifest, isolated / "media")
                    except Exception as clip_exc:
                        failed.append({"clip_id": clip_id, "reason": "media_preparation_failed", "message": str(clip_exc)[:1000]})
                    finally:
                        shutil.rmtree(isolated, ignore_errors=True)
                if not failed:
                    failed = [{"clip_id": None, "reason": "batch_preparation_failed", "message": str(exc)[:1000]}]
                return JSONResponse({"ok": False, "clip_ids": highlight_ids, "valid_ids": [clip_id for clip_id in highlight_ids if all(issue["clip_id"] != clip_id for issue in failed)], "veg_path": str(veg_path), "issues": failed})
            token = secrets.token_urlsafe(32)
            with staged_export_lock:
                expired = [key for key, stage in staged_exports.items() if stage["expires_at"] <= time.time()]
                for key in expired:
                    shutil.rmtree(staged_exports.pop(key)["directory"], ignore_errors=True)
                staged_exports[token] = {"project_id": project_id, "clip_ids": highlight_ids, "directory": str(directory), "manifest_path": str(manifest_path), "prepared_path": str(prepared_path), "veg_path": str(veg_path), "output_paths": output_paths, "requested_settings": requested_settings, "effective_settings": effective_settings, "export_base_name": base_name, "vegas_executable": export_profile["vegas_executable"], "expires_at": time.time() + 1800}
            public_settings = {key: effective_settings[key] for key in ("vegas_width", "vegas_height", "vegas_fps", "slow_motion_high_fps")}
            return JSONResponse({"ok": True, "clip_ids": highlight_ids, "valid_ids": highlight_ids, "veg_path": str(veg_path), "preflight_token": token, "prepared_clips": count, "settings": public_settings, "export_profile": export_profile})
        finally:
            db.close()

    @app.delete("/api/projects/{project_id}/export/preflight/{preflight_token}")
    def cancel_vegas_preflight(project_id: int, preflight_token: str):
        with staged_export_lock:
            staged = staged_exports.get(preflight_token)
            if not staged or staged["project_id"] != project_id:
                raise HTTPException(status_code=404, detail="Export preflight was not found or has expired.")
        discard_staged_export(preflight_token)
        return JSONResponse({"ok": True, "cancelled": True})

    assembly_export_lock = threading.Lock()

    @app.post("/api/projects/{project_id}/assembly/export")
    def export_assembly_to_vegas(project_id: int, request: AssemblyExportRequest):
        if not assembly_export_lock.acquire(blocking=False):
            raise HTTPException(409, "An assembly export is already running.")
        try:
            from ..workflow_preferences import effective_export, export_base_name

            db = conn()
            try:
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    manifest = resolve_assembly(db, project_id, request.draft, include_manifest=True)
                    if manifest_signature(manifest) != request.plan_id:
                        raise HTTPException(409, "The assembly or its sources changed. Run Check timing again.")
                    project = db.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
                    settings = effective_export(db, project_id)
                    output_dir = project_export_paths(config, project)["export_dir"]
                    if request.draft.destination:
                        output_dir = str(resolve_project_output(
                            config, project, "export_dir", request.draft.destination,
                        ))
                    name = request.draft.project_name or export_base_name(settings, project["name"] or "Vegas_Project")
                    base = default_veg_output_path(Path(config["_root"]), name, output_dir)
                    target = base.with_name(f"{base.stem}_assembly_{secrets.token_hex(8)}.veg")
                    job_id = create_vegas_export_job(
                        db, project_id, [clip["id"] for clip in manifest["clips"]], manifest, str(target),
                    )
                try:
                    with tempfile.TemporaryDirectory(prefix="precut-assembly-") as directory:
                        manifest_path = Path(directory) / "assembly.json"
                        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
                        launch_vegas_bridge(
                            manifest_path, target, ROOT / "scripts" / "BuildBlockFrontProject.cs", wait=True,
                            executable=settings["vegas_executable"] or None,
                        )
                except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
                    finish_vegas_export(db, job_id, success=False, error=str(error))
                    raise HTTPException(502, str(error)) from error
                count = finish_vegas_export(db, job_id, success=True)
                export_master(db, project_path(config, config["paths"]["export_json"]))
                add_activity_log(db, f"Exported assembly to VEGAS for project {project['name']}.")
                return {"ok": True, "job_id": job_id, "veg_path": str(target), "marked_used": count}
            finally:
                db.close()
        finally:
            assembly_export_lock.release()

    @app.post("/api/projects/{project_id}/export/vegas")
    def export_project_for_vegas(project_id: int, request: VegasExportRequest):
        db = conn()
        exists = db.execute("SELECT id FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not exists:
            db.close()
            raise HTTPException(status_code=404, detail="Project not found")
        highlight_ids = sorted({highlight_id for highlight_id in request.highlight_ids if highlight_id > 0})
        if not highlight_ids:
            db.close()
            raise HTTPException(status_code=400, detail="Select at least one clip to export.")
        if not request.preflight_token:
            db.close()
            raise HTTPException(status_code=400, detail="Run export preflight before starting VEGAS export.")
        with staged_export_lock:
            staged = staged_exports.get(request.preflight_token)
        if not staged or staged["expires_at"] <= time.time():
            discard_staged_export(request.preflight_token)
            db.close()
            raise HTTPException(status_code=400, detail="Export preflight expired. Run it again.")
        if staged["project_id"] != project_id or staged["clip_ids"] != highlight_ids:
            db.close()
            raise HTTPException(status_code=400, detail="The selected clips changed after preflight. Run it again.")
        try:
            requested_settings = validate_project_settings(request.settings or {})
            if requested_settings != staged.get("requested_settings", {}):
                raise HTTPException(status_code=400, detail="VEGAS batch settings changed after preflight. Run it again.")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        with staged_export_lock:
            if staged.get("consuming"):
                db.close()
                raise HTTPException(status_code=409, detail="This export preflight is already being used.")
            staged["consuming"] = True
        placeholders = ", ".join("?" for _ in highlight_ids)
        matching = db.execute(
            f"""
            SELECT h.id
            FROM highlights h
            JOIN videos v ON v.id = h.video_id
            WHERE v.project_id = ? AND h.id IN ({placeholders})
            """,
            (project_id, *highlight_ids),
        ).fetchall()
        if {int(row["id"]) for row in matching} != set(highlight_ids):
            discard_staged_export(request.preflight_token)
            db.close()
            raise HTTPException(status_code=400, detail="One or more selected clips are not in this project.")
        project = db.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        output_paths = project_export_paths(config, project) if project else None
        if output_paths != staged["output_paths"]:
            discard_staged_export(request.preflight_token)
            db.close()
            return JSONResponse({"ok": False, "error": "Project output paths changed after preflight. Run it again."}, status_code=409)
        output_path = Path(output_paths["vegas_json"])
        count = export_vegas(db, output_path, project_id=project_id, highlight_ids=highlight_ids, project_settings=staged.get("effective_settings"))
        current_manifest = json.loads(output_path.read_text(encoding="utf-8"))
        staged_manifest = json.loads(Path(staged["manifest_path"]).read_text(encoding="utf-8"))
        if current_manifest != staged_manifest:
            discard_staged_export(request.preflight_token)
            db.close()
            return JSONResponse({"ok": False, "error": "Clip details changed after preflight. Run it again before exporting."}, status_code=409)
        project_name = staged.get("export_base_name") or (project["name"] if project and project["name"] else "Vegas_Project")
        veg_path = default_veg_output_path(Path(config["_root"]), project_name, output_paths["export_dir"])
        bridge = ROOT / "scripts" / "BuildBlockFrontProject.cs"
        launched = False
        command: list[str] = []
        prepared_path = Path(staged["prepared_path"])
        job_id = None
        if count > 0:
            manifest = json.loads(output_path.read_text(encoding="utf-8"))
            job_id = create_vegas_export_job(db, project_id, highlight_ids, manifest, str(veg_path))
            try:
                veg_path = veg_path.with_name(f"{veg_path.stem}_export_{job_id}.veg")
                set_vegas_export_target(db, job_id, str(veg_path))
                if veg_path.exists():
                    raise FileExistsError("The VEGAS project target already exists; the existing file was left untouched.")
                if str(veg_path) != staged["veg_path"]:
                    raise RuntimeError("The VEGAS target changed after preflight. Run preflight again.")
                if not prepared_path.is_file():
                    raise RuntimeError("Prepared media expired. Run preflight again.")
                from ..export_assets import persist_prepared_media
                prepared_path = persist_prepared_media(prepared_path, Path(staged["directory"]) / 'media', veg_path, job_id)
                preferred_executable = staged.get("vegas_executable")
                command = launch_vegas_bridge(prepared_path, veg_path, bridge, wait=True, **({"executable": preferred_executable} if preferred_executable else {}))
                launched = True
            except subprocess.CalledProcessError as exc:
                error = f"Video preparation or VEGAS export failed: {(exc.stderr or str(exc))[-2000:]}"
                finish_vegas_export(db, job_id, success=False, error=error)
                discard_staged_export(request.preflight_token)
                db.close()
                return JSONResponse({"ok": False, "job_id": job_id, "clips": count, "path": str(output_path), "veg_path": str(veg_path), "launched": False, "error": error}, status_code=500)
            except (OSError, RuntimeError, ValueError) as exc:
                error = str(exc)
                finish_vegas_export(db, job_id, success=False, error=error)
                discard_staged_export(request.preflight_token)
                db.close()
                return JSONResponse({"ok": False, "job_id": job_id, "clips": count, "path": str(output_path), "veg_path": str(veg_path), "launched": False, "error": error}, status_code=500)
        marked_used = finish_vegas_export(db, job_id, success=True) if launched and job_id is not None else 0
        export_master(db, project_path(config, config["paths"]["export_json"]))
        if launched:
            add_activity_log(db, f"Exported {count} clip(s) to VEGAS for project {project['name']}.")
        discard_staged_export(request.preflight_token)
        db.close()
        return JSONResponse({"ok": True, "job_id": job_id, "clips": count, "marked_used": marked_used, "path": str(output_path), "prepared_path": str(prepared_path), "veg_path": str(veg_path), "launched": launched, "command": command})

    @app.get("/api/highlights")
    def highlights():
        db = conn()
        try:
            exported = {}
            for job in db.execute("SELECT clip_ids_json FROM vegas_export_jobs WHERE state='succeeded'"):
                for clip_id in set(json.loads(job["clip_ids_json"])):
                    exported[clip_id] = exported.get(clip_id, 0) + 1
            rows = db.execute(
                """
                SELECT h.*, v.path, v.id AS video_id
                       , v.project_id AS project_id
                FROM highlights h JOIN videos v ON v.id = h.video_id
                ORDER BY v.path, h.start
                """
            ).fetchall()
            return [
                {
                    "id": row["id"],
                    "video_id": row["video_id"],
                    "project_id": row["project_id"],
                    "source": row["path"],
                    "start": row["start"],
                    "end": row["end"],
                    "category": row["category"],
                    "status": row["status"],
                    "export_count": exported.get(row["id"], 0),
                    "tags": row["tags"],
                    "notes": row["notes"],
                    "confidence": row["confidence"],
                    "approved": None if row["approved"] is None else bool(row["approved"]),
                    "kills": json.loads(row["kills_json"]),
                }
                for row in rows
            ]
        finally:
            db.close()

    @app.get("/api/videos")
    def videos():
        db = conn()
        try:
            settings = get_app_settings(db)
            match_enabled = settings["blockfront_match_enabled"]
            match_archive = list_blockfront_matches(db) if match_enabled else []
            rows = db.execute(
                """
                SELECT v.*, COUNT(h.id) AS clip_count
                FROM videos v
                LEFT JOIN highlights h ON h.video_id = v.id
                GROUP BY v.id
                ORDER BY (julianday(v.recording_time_utc) IS NULL), julianday(v.recording_time_utc), v.path, v.id
                """
            ).fetchall()
            result = [
                {
                    "id": row["id"],
                    "project_id": row["project_id"],
                    "source": row["path"],
                    "missing": not Path(row["path"]).is_file(),
                    "duration": row["duration"],
                    "fps": row["fps"],
                    "width": row["width"],
                    "height": row["height"],
                    "video_codec": row["video_codec"],
                    "audio_codec": row["audio_codec"],
                    "clip_count": row["clip_count"],
                    "review_status": row["review_status"],
                    "event_count": db.execute("SELECT COUNT(*) FROM events WHERE video_id = ?", (row["id"],)).fetchone()[0],
                    "proposal_status": (db.execute("SELECT status FROM detection_proposals WHERE video_id = ? ORDER BY id DESC LIMIT 1", (row["id"],)).fetchone() or {"status": None})["status"],
                    "recording_time_utc": row["recording_time_utc"],
                    "recording_time_source": row["recording_time_source"],
                    "match_id": row["blockfront_match_id"] if match_enabled else "",
                    "match_snapshot": json.loads(row["match_snapshot_json"] or "{}") if match_enabled else {},
                    "match_candidates": find_match_candidates(
                        match_archive, row["recording_time_utc"], float(row["duration"]),
                        settings["match_padding_before_seconds"], settings["match_padding_after_seconds"], row["recording_time_source"],
                    ) if match_enabled else [],
                }
                for row in rows
            ]
            return result
        finally:
            db.close()

    @app.get("/api/videos/{video_id}/events")
    def source_events(video_id: int):
        db = conn()
        try:
            if not db.execute("SELECT id FROM videos WHERE id=?", (video_id,)).fetchone():
                raise HTTPException(status_code=404, detail="Video not found.")
            return [dict(row) for row in db.execute("SELECT id, timestamp, event_type, confidence FROM events WHERE video_id=? ORDER BY timestamp, id", (video_id,))]
        finally:
            db.close()

    @app.get("/api/videos/{video_id}/thumbnail")
    def thumbnail(video_id: int, time: float = Query(default=0, ge=0, le=864000)):
        db = conn()
        try:
            video = db.execute("SELECT * FROM videos WHERE id=?", (video_id,)).fetchone()
        finally:
            db.close()
        if video is None:
            raise HTTPException(status_code=404, detail="Video not found.")
        try:
            path = source_thumbnail(dict(video), time, str(config["paths"].get("ffmpeg", "ffmpeg")), db_path.parent / "thumbnails")
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ValueError, subprocess.SubprocessError, OSError) as exc:
            raise HTTPException(status_code=422, detail="Source preview could not be decoded. The original video is unchanged.") from exc
        return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    @app.get("/final-renders/{render_id}/thumbnail")
    def render_thumbnail(render_id: int, time: float | None = Query(default=None, ge=0, le=864000)):
        db = conn()
        try:
            render = db.execute("SELECT * FROM final_renders WHERE id=?", (render_id,)).fetchone()
        finally:
            db.close()
        if render is None:
            raise HTTPException(status_code=404, detail="Final render not found.")
        video = {"path": render["path"], "sha256": f"render:{render['id']}:{render['mtime_ns']}", "size_bytes": render["size_bytes"], "duration": render["duration"]}
        try:
            preview_time = min(2, float(render["duration"]) / 10) if time is None else min(time, max(0, float(render["duration"]) - .001))
            path = source_thumbnail(video, preview_time, str(config["paths"].get("ffmpeg", "ffmpeg")), db_path.parent / "thumbnails")
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ValueError, subprocess.SubprocessError, OSError) as exc:
            raise HTTPException(status_code=422, detail="Final render preview could not be decoded.") from exc
        return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    @app.post("/api/videos/{video_id}/match")
    def update_video_match(video_id: int, request: VideoMatchUpdate):
        db = conn()
        try:
            if not get_app_settings(db)["blockfront_match_enabled"]:
                raise HTTPException(409, "Match analysis is disabled.")
            match = None
            if request.match_id:
                match = db.execute("SELECT match_json FROM blockfront_matches WHERE match_id=?", (request.match_id,)).fetchone()
                if not match:
                    raise HTTPException(status_code=404, detail="That match is not in the local archive. Sync matches first.")
                match = json.loads(match["match_json"])
            try:
                set_video_match(db, video_id, match)
            except ValueError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            return {"ok": True, "match": match}
        finally:
            db.close()

    @app.post("/api/videos/{video_id}/relink")
    def relink_video(video_id: int, request: RelinkVideoRequest):
        db = conn()
        try:
            video = db.execute("SELECT path, sha256, size_bytes FROM videos WHERE id=?", (video_id,)).fetchone()
            if not video:
                raise HTTPException(status_code=404, detail="Video not found.")
            if Path(video["path"]).is_file():
                raise HTTPException(status_code=409, detail="The existing source file is still available.")
            replacement = Path(request.path).expanduser().resolve()
            if replacement.suffix.lower() not in VIDEO_EXTENSIONS:
                raise HTTPException(status_code=422, detail="Choose a supported video file.")
            if not replacement.is_file():
                raise HTTPException(status_code=404, detail="The selected replacement file does not exist.")
            replacement_key = os.path.normcase(os.path.abspath(str(replacement)))
            duplicate_paths = db.execute("SELECT id, path FROM videos WHERE id<>?", (video_id,)).fetchall()
            if any(os.path.normcase(os.path.abspath(str(row["path"]))) == replacement_key for row in duplicate_paths):
                raise HTTPException(status_code=409, detail="That file is already linked to another video.")
            try:
                replacement_size = replacement.stat().st_size
                replacement_hash = file_hash(replacement)
            except OSError as exc:
                raise HTTPException(status_code=422, detail="The selected replacement file could not be read.") from exc
            if replacement_size != int(video["size_bytes"]) or replacement_hash != str(video["sha256"]):
                raise HTTPException(status_code=409, detail="The selected file does not match the original source media.")
            try:
                db.execute("UPDATE videos SET path=? WHERE id=?", (str(replacement), video_id))
                db.commit()
            except sqlite3.IntegrityError as exc:
                raise HTTPException(status_code=409, detail="That file is already linked to another video.") from exc
            return JSONResponse({"ok": True, "video_id": video_id, "path": str(replacement)})
        finally:
            db.close()

    @app.get("/api/videos/{video_id}/detection-proposal")
    def detection_proposal(video_id: int):
        db = conn()
        try:
            proposal = latest_detection_proposal(db, video_id)
        finally:
            db.close()
        if proposal is None:
            raise HTTPException(status_code=404, detail="No redetection proposal is available.")
        return proposal

    @app.post("/api/videos/{video_id}/detection-proposals/{proposal_id}/apply")
    def apply_video_detection_proposal(video_id: int, proposal_id: int):
        db = conn()
        try:
            result = apply_detection_proposal(db, video_id, proposal_id)
            if result is None:
                raise HTTPException(status_code=409, detail="This proposal is no longer pending.")
            export_master(db, project_path(config, config["paths"]["export_json"]))
            add_activity_log(db, f"Applied detection proposal #{proposal_id}: {result['events_added']} events, {result['clips_added']} draft clips")
            return {"ok": True, **result}
        finally:
            db.close()

    @app.get("/media/{highlight_id}")
    def media(highlight_id: int):
        db = conn()
        try:
            row = db.execute(
                "SELECT v.path FROM highlights h JOIN videos v ON v.id = h.video_id WHERE h.id = ?",
                (highlight_id,),
            ).fetchone()
        finally:
            db.close()
        if not row:
            raise HTTPException(status_code=404, detail="Highlight not found")
        path = Path(row["path"])
        if not path.exists():
            raise HTTPException(status_code=404, detail=f"Source file missing: {path}")
        return FileResponse(path)

    @app.get("/media/video/{video_id}")
    def media_video(video_id: int):
        db = conn()
        try:
            row = db.execute("SELECT path FROM videos WHERE id = ?", (video_id,)).fetchone()
        finally:
            db.close()
        if not row:
            raise HTTPException(status_code=404, detail="Video not found")
        path = Path(row["path"])
        if not path.exists():
            raise HTTPException(status_code=404, detail=f"Source file missing: {path}")
        return FileResponse(path)

    @app.get("/api/desktop/items/{kind}/{item_id}/path")
    def registered_item_path(kind: str, item_id: int):
        queries = {
            "video": "SELECT path FROM videos WHERE id=?",
            "clip": "SELECT v.path FROM highlights h JOIN videos v ON v.id=h.video_id WHERE h.id=?",
            "render": "SELECT path FROM final_renders WHERE id=?",
            "project": "SELECT input_dir AS path FROM projects WHERE id=?",
        }
        if kind not in queries or item_id < 1:
            raise HTTPException(status_code=400, detail="Unsupported library item")
        db = conn()
        try:
            row = db.execute(queries[kind], (item_id,)).fetchone()
            if not row or not row["path"]:
                raise HTTPException(status_code=404, detail="Registered path not found")
            value = row["path"].splitlines()[0].strip() if kind == "project" else row["path"]
            path = project_path(config, value).resolve()
            if not path.exists() or (kind == "project" and not path.is_dir()) or (kind != "project" and not path.is_file()):
                raise HTTPException(status_code=404, detail="Registered file or folder is missing")
            return {"path": str(path)}
        finally:
            db.close()

    @app.post("/api/highlights/{highlight_id}/duplicate")
    def duplicate_highlight(highlight_id: int):
        db = conn()
        try:
            row = db.execute("SELECT * FROM highlights WHERE id=?", (highlight_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Highlight not found")
            cursor = db.execute("""INSERT INTO highlights(video_id,start,end,category,status,tags,notes,confidence,approved,kills_json)
                VALUES(?,?,?,?,'draft',?,?,?,NULL,?)""", (row["video_id"],row["start"],row["end"],row["category"] + " (copy)",row["tags"],row["notes"],row["confidence"],row["kills_json"]))
            db.commit()
            export_master(db, project_path(config, config["paths"]["export_json"]))
            return {"ok": True, "id": cursor.lastrowid}
        finally:
            db.close()

    @app.post("/api/videos/{video_id}/event-clip")
    def create_event_clip(video_id: int, payload: dict[str, Any]):
        timestamp, event_type = payload.get("time"), payload.get("event_type")
        if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)) or not math.isfinite(timestamp) or not isinstance(event_type, str):
            raise HTTPException(status_code=400, detail="Invalid event")
        db = conn()
        try:
            video = db.execute("SELECT duration,project_id FROM videos WHERE id=?", (video_id,)).fetchone()
            if not video:
                raise HTTPException(status_code=404, detail="Video not found")
            occurrences = [{"time": float(row["timestamp"]), "type": row["event_type"]} for row in db.execute("SELECT timestamp,event_type FROM events WHERE video_id=?", (video_id,))]
            if not occurrences:
                occurrences = [event for row in db.execute("SELECT kills_json FROM highlights WHERE video_id=?", (video_id,)) for event in json.loads(row["kills_json"]) if isinstance(event, dict) and isinstance(event.get("time"), (int, float)) and isinstance(event.get("type"), str)]
            occurrences = list({(float(event["time"]), event["type"]): event for event in occurrences}.values())
            if not 0 <= timestamp <= video["duration"] or not any(abs(event["time"]-timestamp) < 0.001 and event["type"] == event_type for event in occurrences):
                raise HTTPException(status_code=400, detail="Event not found in this video")
            from ..workflow_preferences import effective_detector
            preferences = effective_detector(db, config, video["project_id"])
            start = max(0, timestamp-preferences["pre_roll"])
            end = min(video["duration"], timestamp+preferences["post_roll"])
            if end <= start:
                raise HTTPException(status_code=400, detail="Clip padding must create a nonempty range")
            events = [{"time": float(event["time"]), "type": event["type"]} for event in occurrences if start <= event["time"] <= end]
            tags = ", ".join(dict.fromkeys(event["type"] for event in events))
            cursor = db.execute("""INSERT INTO highlights(video_id,start,end,category,status,tags,notes,confidence,approved,kills_json)
                VALUES(?,?,?, 'HIGHLIGHT','draft',?,'Created from event marker',1,NULL,?)""", (video_id,start,end,tags,json.dumps(events)))
            db.commit()
            export_master(db, project_path(config, config["paths"]["export_json"]))
            return {"ok": True, "id": cursor.lastrowid}
        finally:
            db.close()

    @app.post("/api/highlights/{highlight_id}")
    def update(highlight_id: int, update: ReviewUpdate):
        if update.end <= update.start:
            raise HTTPException(status_code=400, detail="End must be greater than start.")
        db = conn()
        try:
            exists = db.execute("SELECT id FROM highlights WHERE id = ?", (highlight_id,)).fetchone()
            if not exists:
                raise HTTPException(status_code=404, detail="Highlight not found")
            category = update.category.strip() if update.category else None
            status = update.status.strip() if update.status else None
            tags = update.tags.strip() if update.tags else ""
            notes = update.notes.strip() if update.notes else ""
            try:
                if status is None and update.approved is None:
                    db.execute("UPDATE highlights SET start=?,end=?,category=COALESCE(?,category),tags=?,notes=?,updated_at=CURRENT_TIMESTAMP WHERE id=?", (update.start,update.end,category,tags,notes,highlight_id))
                    db.commit()
                else:
                    set_review(db, highlight_id, update.approved, update.start, update.end, category, status, tags, notes)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
            export_master(db, project_path(config, config["paths"]["export_json"]))
            return JSONResponse({"ok": True})
        finally:
            db.close()

    @app.post("/api/highlights/{highlight_id}/flag")
    def flag_highlight(highlight_id: int, payload: dict[str, Any]):
        status = payload.get("status")
        if not isinstance(status, str) or status not in {"draft", "candidate", "selected", "rejected"}:
            raise HTTPException(status_code=400, detail="Unsupported review flag")
        db = conn()
        try:
            cursor = db.execute("UPDATE highlights SET status=?, approved=?, updated_at=CURRENT_TIMESTAMP WHERE id=?", (status, int(status == "selected"), highlight_id))
            if cursor.rowcount != 1:
                raise HTTPException(status_code=404, detail="Highlight not found")
            from ..db import protect_pending_export_decision
            protect_pending_export_decision(db, highlight_id)
            db.commit()
            export_master(db, project_path(config, config["paths"]["export_json"]))
            return {"ok": True, "status": status}
        finally:
            db.close()

    @app.post("/api/highlights")
    def create_highlight(create: HighlightCreate):
        if create.end <= create.start:
            raise HTTPException(status_code=400, detail="End must be greater than start.")
        db = conn()
        try:
            video = db.execute("SELECT id FROM videos WHERE path = ?", (create.source,)).fetchone()
            if not video:
                raise HTTPException(status_code=404, detail="Source video not found")
            category = create.category.strip() if create.category else "HIGHLIGHT"
            status = create.status.strip() if create.status else "draft"
            tags = create.tags.strip() if create.tags else ""
            notes = create.notes.strip() if create.notes else ""
            try:
                highlight_id = add_highlight(db, int(video["id"]), create.start, create.end, category, status, tags, notes)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
            export_master(db, project_path(config, config["paths"]["export_json"]))
            return JSONResponse({"ok": True, "id": highlight_id})
        finally:
            db.close()

    @app.delete("/api/highlights/{highlight_id}")
    def remove_highlight(highlight_id: int):
        db = conn()
        try:
            exists = db.execute("SELECT id FROM highlights WHERE id = ?", (highlight_id,)).fetchone()
            if not exists:
                raise HTTPException(status_code=404, detail="Highlight not found")
            delete_highlight(db, highlight_id)
            export_master(db, project_path(config, config["paths"]["export_json"]))
            return JSONResponse({"ok": True})
        finally:
            db.close()

    @app.delete("/api/videos/{video_id}")
    def remove_video(video_id: int):
        db = conn()
        try:
            try:
                source_roots = video_source_roots(db, config, video_id)
                path = assert_video_delete_allowed(db, video_id, source_roots)
                send_to_recycle_bin(path)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            except Exception as exc:
                raise HTTPException(status_code=500, detail=str(exc)) from exc
            delete_video_record(db, video_id)
            export_master(db, project_path(config, config["paths"]["export_json"]))
            return JSONResponse({"ok": True, "deleted": str(path)})
        finally:
            db.close()

    @app.post("/api/videos/{video_id}/review")
    def update_video_review(video_id: int, update: VideoReviewUpdate):
        db = conn()
        try:
            try:
                set_video_review_status(db, video_id, update.review_status)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            export_master(db, project_path(config, config["paths"]["export_json"]))
            return JSONResponse({"ok": True})
        finally:
            db.close()

    @app.post("/api/videos/{video_id}/detect")
    def detect(video_id: int):
        db = conn()
        try:
            row = db.execute("SELECT path FROM videos WHERE id = ?", (video_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Video not found")
            detected = db.execute("SELECT (EXISTS(SELECT 1 FROM events WHERE video_id = ?) OR EXISTS(SELECT 1 FROM highlights WHERE video_id = ? AND notes LIKE 'AUTO_SCORE:%')) AS detected", (video_id, video_id)).fetchone()["detected"]
        finally:
            db.close()
        mode = "proposal" if detected else "detect"
        job_db = conn()
        try:
            def persist_manual_job():
                set_detection_job(job_db, video_id, "queued", mode)
                detection_errors.pop(video_id, None)
            result = enqueue_detection_job(video_id, detection_jobs, detection_states, detection_state_lock, mode=mode, modes=detection_modes, on_enqueue=persist_manual_job)
        finally:
            job_db.close()
        if not result["queued"]:
            return JSONResponse({"ok": True, "already_queued": True, "state": detection_states.get(video_id), "position": result["position"]})
        log_detection(f"Detection queued ({result['position']}): {Path(row['path']).name}")
        detection_logger.info("queue add video_id=%s name=%s position=%s", video_id, Path(row["path"]).name, result["position"])
        return JSONResponse({"ok": True, "state": "queued", "mode": mode, "position": result["position"]})

    @app.delete("/api/videos/{video_id}/detect")
    def cancel_detect(video_id: int):
        name = video_name(video_id)
        with detection_state_lock:
            state = detection_states.get(video_id)
            if state not in {"queued", "detecting"}:
                return JSONResponse({"ok": True, "cancelled": False})
            detection_cancellations.add(video_id)
            if state == "queued":
                detection_states.pop(video_id, None)
            else:
                detection_states[video_id] = "cancelling"
            process = detection_processes.get(video_id)
        job_db = conn()
        try:
            set_detection_job(job_db, video_id, "cancelled" if state == "queued" else "cancelling", detection_modes.get(video_id, "detect"))
        finally:
            job_db.close()
        if process and process.poll() is None:
            process.terminate()
        log_detection(f"Detection cancellation requested: {name}")
        detection_logger.info("cancel requested video_id=%s name=%s prior_state=%s", video_id, name, state)
        return JSONResponse({"ok": True, "cancelled": True, "state": "cancelling" if state == "detecting" else "removed"})

    @app.post('/api/highlights/{highlight_id}/apply-name')
    def apply_clip_name(highlight_id: int):
        """Apply the configured naming pattern using basic event and clip data."""
        db = conn()
        try:
            clip = db.execute('SELECT * FROM highlights WHERE id=?', (highlight_id,)).fetchone()
            if not clip:
                raise HTTPException(404, 'Highlight not found')
            video = db.execute('SELECT * FROM videos WHERE id=?', (clip['video_id'],)).fetchone()
            settings = get_app_settings(db)
            match = json.loads(video['match_snapshot_json'] or '{}') if settings['blockfront_match_enabled'] else {}
            recording = video['recording_time_utc']
            local = datetime.fromisoformat(recording.replace('Z', '+00:00')).astimezone() if recording else None
            occurrences = json.loads(clip['kills_json'] or '[]')
            types = list(dict.fromkeys(event.get('type', '') for event in occurrences if event.get('type')))
            number = db.execute('SELECT count(*) FROM highlights WHERE video_id=? AND id<=?', (video['id'], highlight_id)).fetchone()[0]
            name = format_clip_name(settings['clip_name_pattern'], {
                'map': match.get('map', ''), 'game': match.get('game', ''), 'result': match.get('result', ''),
                'event_type': ' + '.join(types) or 'highlight', 'event_tags': clip['tags'],
                'date': local.strftime('%Y-%m-%d') if local else '', 'time': local.strftime('%H-%M-%S') if local else '',
                'video': Path(video['path']).stem, 'clip_number': number,
            })
            db.execute('UPDATE highlights SET category=?,updated_at=CURRENT_TIMESTAMP WHERE id=?', (name, highlight_id))
            db.commit()
            export_master(db, project_path(config, config['paths']['export_json']))
            return {'category': name}
        finally:
            db.close()

    from ..workflow_preferences import install_workflow_routes
    install_workflow_routes(app, db_path, config)
    from .navigation_preferences import attach_navigation_routes
    attach_navigation_routes(app, config)
    if mcp_token:
        def agent_trim(project_id, clip_id, bounds):
            db = conn()
            try:
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    result = trim_assembly_clip(db, project_id, clip_id, bounds)
                export_master(db, project_path(config, config["paths"]["export_json"]))
                add_activity_log(db, f"Local agent trimmed clip {clip_id} in project {project_id}.")
                return result
            finally:
                db.close()

        def agent_move_sources(target_project_id, request):
            db = conn()
            try:
                result = move_sources(db, target_project_id, request)
                add_activity_log(db, f"Local agent moved {len(result['items'])} videos to project {target_project_id}.")
                return result
            finally:
                db.close()

        preview_limit = threading.BoundedSemaphore(2)

        def agent_thumbnail(video_id, seconds):
            if not preview_limit.acquire(blocking=False):
                raise HTTPException(429, "Too many active source previews.")
            try:
                image = thumbnail(video_id, seconds)
                with Path(image.path).open("rb") as handle:
                    data = handle.read(1_048_577)
                if len(data) > 1_048_576 or not data.startswith(bytes((255, 216))):
                    raise HTTPException(422, "Unexpected source preview size or type.")
                return data
            except OSError as error:
                raise HTTPException(422, "Source preview unavailable.") from error
            finally:
                preview_limit.release()

        def agent_diagnostics():
            from .. import __version__ as package_version
            database_path = Path(db_path).resolve()
            try:
                db = conn()
                try:
                    integrity = db.execute("PRAGMA quick_check").fetchone()[0]
                    project_count = db.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
                    source_count = db.execute("SELECT COUNT(*) FROM videos").fetchone()[0]
                    clip_count = db.execute("SELECT COUNT(*) FROM highlights").fetchone()[0]
                    active_exports = db.execute(
                        "SELECT COUNT(*) FROM vegas_export_jobs WHERE state='started'"
                    ).fetchone()[0]
                finally:
                    db.close()
                database_error = None
            except sqlite3.DatabaseError as error:
                integrity = "error"
                project_count = source_count = clip_count = active_exports = None
                database_error = str(error)
            try:
                free_bytes = shutil.disk_usage(database_path.parent).free
            except OSError:
                free_bytes = None
            ffmpeg = config.get("paths", {}).get("ffmpeg", "ffmpeg")
            queue = detection_snapshot()
            return {
                "version": package_version,
                "python": platform.python_version(),
                "platform": platform.platform(),
                "application_root": str(ROOT),
                "data_root": str(database_path.parent),
                "database": {
                    "path": str(database_path),
                    "integrity": integrity,
                    "error": database_error,
                    "project_count": project_count,
                    "source_count": source_count,
                    "clip_count": clip_count,
                    "active_exports": active_exports,
                    "disk_free_bytes": free_bytes,
                },
                "detector_version": DETECTOR_VERSION,
                "ffmpeg": {
                    "configured_path": str(ffmpeg),
                    "resolved_path": shutil.which(str(ffmpeg)) or (str(Path(ffmpeg).resolve()) if Path(ffmpeg).is_file() else None),
                    "available": bool(shutil.which(str(ffmpeg)) or Path(ffmpeg).is_file()),
                },
                "logical_processors": os.cpu_count(),
                "processing": processing_status(),
                "detection_queue": detection_queue_status(),
                "detection_jobs": list(queue.values()),
            }

        def agent_processing_scope(video_id):
            from ..workflow_preferences import detection_config
            db = conn()
            try:
                video = db.execute(
                    "SELECT project_id, video_codec, width, height FROM videos WHERE id=?",
                    (video_id,),
                ).fetchone()
                if not video:
                    raise HTTPException(404, "Video not found.")
                cfg = detection_config(db, config, video["project_id"])
                return cfg, video["video_codec"], video["width"], video["height"]
            finally:
                db.close()

        def agent_read_processing(video_id):
            from ..processing_profile import processing_profile_summary
            return processing_profile_summary(*agent_processing_scope(video_id))

        def agent_update_processing(video_id, revision, options):
            from ..processing_policy import DecodeOptions
            from ..processing_profile import set_processing_override
            result = set_processing_override(
                *agent_processing_scope(video_id),
                revision,
                DecodeOptions(**options.model_dump()) if options else None,
            )
            db = conn()
            try:
                add_activity_log(db, f"Local agent updated the processing profile for video {video_id}.")
            finally:
                db.close()
            return result

        def agent_list_logs():
            db = conn()
            try:
                count = db.execute("SELECT COUNT(*) FROM activity_logs").fetchone()[0]
            finally:
                db.close()
            return {"items": [{"name": "activity", "kind": "database", "records": count}]}

        def agent_read_log(name, offset, limit):
            if name != "activity":
                raise ValueError("Unknown application log name. Call list_application_logs first.")
            db = conn()
            try:
                rows = db.execute(
                    "SELECT id, created_at, message FROM activity_logs ORDER BY id DESC LIMIT ? OFFSET ?",
                    (limit, offset),
                ).fetchall()
                return {"name": name, "offset": offset, "items": [dict(row) for row in rows]}
            finally:
                db.close()

        from .agent_database import (
            execute_database_batch,
            execute_database_sql,
            list_database_files,
            query_database,
        )

        backup_path = db_path.parent / "backups"
        database_tools = {
            "list_files": lambda: list_database_files(db_path, backup_path),
            "query": lambda sql, parameters, selected_path, limit: query_database(
                db_path, backup_path, sql, parameters, selected_path, limit
            ),
            "execute": lambda sql, parameters, selected_path: execute_database_sql(
                db_path, backup_path, sql, parameters, selected_path
            ),
            "execute_batch": lambda statements, selected_path: execute_database_batch(
                db_path, backup_path, statements, selected_path
            ),
        }

        async def agent_host(action, arguments):
            bridge_url = os.environ.get("PRECUTTOOL_HOST_BRIDGE_URL", "")
            bridge_token = os.environ.get("PRECUTTOOL_HOST_BRIDGE_TOKEN", "")
            if not bridge_url or not bridge_token:
                raise ValueError("The desktop host bridge is unavailable in this session.")
            import httpx
            async with httpx.AsyncClient(timeout=180) as client:
                response = await client.post(
                    bridge_url,
                    json={"action": action, "arguments": arguments},
                    headers={"Authorization": f"Bearer {bridge_token}"},
                )
            try:
                result = response.json()
            except ValueError:
                result = {"detail": response.text[:1000]}
            if not response.is_success:
                raise ValueError(result.get("detail", "Desktop host operation failed."))
            return result

        agent_dispatch = app_operation_dispatcher(app, desktop_token)
        agent_app, lifespan = build_local_agent(
            projects, highlights, detection_queue_status, videos, source_events, layouts, assemblies,
            editor={
                "trim": agent_trim,
                "detect": detect,
                "cancel": cancel_detect,
                "flag": flag_highlight,
            },
            management={
                "move_sources": agent_move_sources,
                "relink": lambda video_id, path: relink_video(
                    video_id, RelinkVideoRequest(path=path)
                ),
                **agent_dispatch,
            },
            thumbnail=agent_thumbnail,
            doctor=agent_diagnostics,
            performance={"read": agent_read_processing, "update": agent_update_processing},
            database=database_tools,
            host=agent_host,
            logs={"list": agent_list_logs, "read": agent_read_log},
        )
        review_lifespan = app.router.lifespan_context

        @asynccontextmanager
        async def combined_lifespan(application):
            async with review_lifespan(application), lifespan(application):
                yield

        app.router.lifespan_context = combined_lifespan
        app.mount(MCP_MOUNT, agent_app, name="local-agent")
    return app
