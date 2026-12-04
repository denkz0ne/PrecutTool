from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

from .config import ROOT, load_config, project_path
from .db import connect, replace_events, replace_highlights, upsert_video
from .detection import scan_video
from .engagement import make_highlights
from .export import export_master, export_vegas
from .ffmpeg import iter_videos
from .ingest import media_info
from .vegas_prepare import prepare_vegas_media
from .vegas_bridge import launch_vegas_bridge


def database_path(config: dict) -> Path:
    return project_path(config, config["paths"]["database"])


def ignored_video(path: Path, config: dict) -> bool:
    ignored = {name.lower() for name in config["paths"].get("ignore_dirs", [])}
    return any(part.lower() in ignored for part in path.parts)


def command_scan(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    ffprobe = Path(config["paths"]["ffprobe"])
    conn = connect(database_path(config))
    source = Path(args.source)
    if not source.exists():
        raise SystemExit(f"Source path does not exist: {source}")
    videos = [video for video in iter_videos(source) if not ignored_video(video, config)]
    for index, video in enumerate(videos, 1):
        info = media_info(ffprobe, video)
        video_id = upsert_video(conn, info)
        print(f"[{index}/{len(videos)}] video #{video_id}: {video.name} ({info['duration']:.2f}s, {info['video_codec']}, {info['width']}x{info['height']})")
    export_master(conn, project_path(config, config["paths"]["export_json"]))
    print(f"Scanned {len(videos)} video(s).")
    return 0


def detect_rows(conn, config: dict, rows, diagnostic=None) -> None:
    from .db import get_app_settings

    config = {**config, "_gpu_requested": get_app_settings(conn)["processing_gpu"]}
    for index, row in enumerate(rows, 1):
        path = Path(row["path"])
        print(f"[{index}/{len(rows)}] detecting: {path.name}")
        events = scan_video(
            path,
            int(row["id"]),
            config,
            float(row["duration"]),
            int(row["width"]),
            int(row["height"]),
            str(row["video_codec"]),
            diagnostic=diagnostic,
        )
        highlights = make_highlights(int(row["id"]), float(row["duration"]), events, config)
        replace_events(conn, int(row["id"]), events)
        replace_highlights(conn, int(row["id"]), highlights)
        print(f"  events={len(events)} highlights={len(highlights)}")


def command_detect(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    conn = connect(database_path(config))
    if args.video_id:
        rows = conn.execute("SELECT * FROM videos WHERE id = ? ORDER BY path", (args.video_id,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM videos ORDER BY path").fetchall()
    if args.limit:
        rows = rows[: args.limit]
    detect_rows(conn, config, rows, diagnostic=(print if args.debug else None))
    export_master(conn, project_path(config, config["paths"]["export_json"]))
    return 0


def command_benchmark(args: argparse.Namespace) -> int:
    from .processing_benchmark import benchmark_processing
    from .processing_profile import persist_cpu_calibration

    config = load_config(args.config)
    try:
        report = benchmark_processing(config, Path(args.source), start=args.start, seconds=args.seconds)
        if args.save_cpu_profile or args.save_processing_profile:
            report["profile_saved"] = persist_cpu_calibration(config, report, include_gpu=args.save_processing_profile)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Calibration failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


def command_prepare(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    ffprobe = Path(config["paths"]["ffprobe"])
    conn = connect(database_path(config))
    sources = [Path(source) for source in (args.source or config["paths"].get("sources", []))]
    if not sources:
        raise SystemExit("No source folders configured.")
    scanned = 0
    for source in sources:
        if not source.exists():
            print(f"Skipping missing source: {source}")
            continue
        videos = [video for video in iter_videos(source) if not ignored_video(video, config)]
        for video in videos:
            before = conn.execute("SELECT id FROM videos WHERE path = ?", (str(video.resolve()),)).fetchone()
            if before is not None:
                continue
            info = media_info(ffprobe, video)
            video_id = upsert_video(conn, info)
            if before is None:
                scanned += 1
                print(f"new video #{video_id}: {video.name}")
    rows = conn.execute(
        """
        SELECT v.*
        FROM videos v
        LEFT JOIN highlights h ON h.video_id = v.id
        WHERE h.id IS NULL
        ORDER BY v.path
        """
    ).fetchall()
    if args.limit:
        rows = rows[: args.limit]
    print(f"Preparing {len(rows)} video(s) without clips.")
    detect_rows(conn, config, rows)
    export_master(conn, project_path(config, config["paths"]["export_json"]))
    print(f"Added {scanned} new video(s).")
    return 0


def command_review(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    try:
        import uvicorn
        from .review.app import create_app
    except Exception as exc:
        raise SystemExit(f"Review UI needs FastAPI/Uvicorn installed. Run: py -3.12 -m pip install fastapi uvicorn. Detail: {exc}")

    async def serve_review() -> None:
        shutdown_requested = asyncio.Event()
        app = create_app(config)
        app.state.shutdown_callback = shutdown_requested.set
        server = uvicorn.Server(
            uvicorn.Config(app, host=config["review"]["host"], port=int(config["review"]["port"]))
        )
        server_task = asyncio.create_task(server.serve())
        shutdown_task = asyncio.create_task(shutdown_requested.wait())
        done, _ = await asyncio.wait(
            {server_task, shutdown_task}, return_when=asyncio.FIRST_COMPLETED
        )
        if server_task in done:
            shutdown_task.cancel()
            await server_task
            return
        server.should_exit = True
        await server_task

    asyncio.run(serve_review())
    return 0


def command_migrate_db(args: argparse.Namespace) -> int:
    from .migration import migrate_legacy_database

    try:
        counts = migrate_legacy_database(args.source, args.destination, ffprobe=args.ffprobe)
    except (OSError, ValueError) as exc:
        print(f"Database migration failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(counts, sort_keys=True))
    return 0


def command_restore_db(args: argparse.Namespace) -> int:
    from .restore import restore_database

    config = load_config(args.config)
    database = database_path(config)
    try:
        result = restore_database(database, Path(args.source), database.parent / "backups", ffprobe=Path(config["paths"]["ffprobe"]))
    except (OSError, ValueError, sqlite3.DatabaseError) as exc:
        print(f"Database restore failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({
        "snapshot_path": str(result.snapshot_path),
        "quarantined_sidecars": [str(path) for path in result.quarantined_sidecars],
    }, sort_keys=True))
    return 0


def command_rollback_db(args: argparse.Namespace) -> int:
    from .restore import rollback_database

    config = load_config(args.config)
    try:
        quarantined = rollback_database(
            database_path(config), Path(args.snapshot), [Path(path) for path in args.sidecar]
        )
    except (OSError, ValueError, sqlite3.DatabaseError) as exc:
        print(f"Database rollback failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"quarantined_sidecars": [str(path) for path in quarantined]}, sort_keys=True))
    return 0


def command_finalize_restore(args: argparse.Namespace) -> int:
    from .restore import finalize_restore

    config = load_config(args.config)
    try:
        finalize_restore(database_path(config), [Path(path) for path in args.sidecar])
    except (OSError, ValueError) as exc:
        print(f"Database restore cleanup failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"removed": len(args.sidecar)}, sort_keys=True))
    return 0


def command_vegas(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    conn = connect(database_path(config))
    vegas_json = project_path(config, config["paths"]["vegas_json"])
    count = export_vegas(conn, vegas_json)
    output = Path(args.output).resolve()
    bridge = ROOT / "scripts" / "BuildBlockFrontProject.cs"
    print(f"Approved clips exported: {count}")
    print(f"VEGAS input JSON: {vegas_json}")
    print(f"VEGAS bridge script: {bridge}")
    print(f"Target VEG file: {output}")
    prepared_json = vegas_json
    if count:
        prepared_json = prepare_vegas_media(Path(config["paths"]["ffmpeg"]), vegas_json, vegas_json.parent / "vegas_media")
        print(f"Prepared VEGAS media JSON: {prepared_json}")
    if args.launch:
        try:
            launch_vegas_bridge(prepared_json, output, bridge, wait=True)
        except FileNotFoundError:
            print("VEGAS executable was not found on PATH. Open VEGAS and run the bridge script manually.")
            return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bf-highlight")
    parser.add_argument("--config", default=None, help="Path to pipeline YAML config.")
    sub = parser.add_subparsers(dest="command", required=True)
    scan = sub.add_parser("scan", help="Ingest video metadata with ffprobe.")
    scan.add_argument("source", help="Source video file or folder.")
    scan.set_defaults(func=command_scan)
    prepare = sub.add_parser("prepare", help="Scan configured sources and detect videos that have no clips yet.")
    prepare.add_argument("source", nargs="*", help="Optional source video file/folder override.")
    prepare.add_argument("--limit", type=int, default=0, help="Only detect the first N videos without clips.")
    prepare.set_defaults(func=command_prepare)
    detect = sub.add_parser("detect", help="Run fast local event detection and highlight merging.")
    detect.add_argument("--limit", type=int, default=0, help="Only process the first N indexed videos.")
    detect.add_argument("--video-id", type=int, default=0, help="Process one indexed video by database id.")
    detect.add_argument("--debug", action="store_true", help="Print OCR observations, classified events, and detector summary.")
    detect.set_defaults(func=command_detect)
    benchmark = sub.add_parser("benchmark", help="Compare decode options against the detector on an isolated excerpt.")
    benchmark.add_argument("source")
    benchmark.add_argument("--start", type=float, default=0)
    benchmark.add_argument("--seconds", type=float, default=12)
    benchmark.add_argument("--save-processing-profile", action="store_true", help="Save verified CPU and GPU recommendations.")
    benchmark.add_argument("--save-cpu-profile", action="store_true", help="Save a verified CPU recommendation for this workload.")
    benchmark.set_defaults(func=command_benchmark)
    review = sub.add_parser("review", help="Start local highlight review UI.")
    review.set_defaults(func=command_review)
    vegas = sub.add_parser("vegas", help="Export approved highlights for VEGAS bridge.")
    vegas.add_argument("--output", required=True, help="Output .veg path.")
    vegas.add_argument("--launch", action="store_true", help="Try launching VEGAS with the bridge script.")
    vegas.set_defaults(func=command_vegas)
    migrate = sub.add_parser("migrate-db", help="Safely copy and migrate an existing PrecutTool SQLite database.")
    migrate.add_argument("--source", required=True, help="Existing legacy SQLite database.")
    migrate.add_argument("--destination", required=True, help="New per-user database destination; must not exist.")
    migrate.add_argument("--ffprobe", default=None, help="Optional ffprobe executable for recovering missing video timestamps.")
    migrate.set_defaults(func=command_migrate_db)
    restore = sub.add_parser("restore-db", help="Restore a verified SQLite backup while the review service is offline.")
    restore.add_argument("--source", required=True, help="SQLite backup to restore; the active DB is never a valid source.")
    restore.set_defaults(func=command_restore_db)
    rollback = sub.add_parser("rollback-db", help="Roll back a failed database restore from its preserved snapshot.")
    rollback.add_argument("--snapshot", required=True, help="Verified pre-restore snapshot.")
    rollback.add_argument("--sidecar", action="append", default=[], help="Quarantined sidecar path from restore JSON.")
    rollback.set_defaults(func=command_rollback_db)
    finalize = sub.add_parser("finalize-db-restore", help="Remove quarantined sidecars after successful startup verification.")
    finalize.add_argument("--sidecar", action="append", default=[], help="Quarantined sidecar path from restore JSON.")
    finalize.set_defaults(func=command_finalize_restore)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
