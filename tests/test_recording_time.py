from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
from unittest.mock import patch

from bf_highlight.db import connect, upsert_blockfront_matches
from bf_highlight.ingest import backfill_recording_times, recording_time_info
from bf_highlight.review.app import create_app
from fastapi.testclient import TestClient


def test_nvidia_dvr_filename_provides_local_capture_end_timestamp(tmp_path: Path):
    video = tmp_path / "Minecraft 2026.10.08 - 20.30.49.46.DVR.mp4"
    video.write_bytes(b"video")
    probe = {"format": {"tags": {}}, "streams": []}

    value, source = recording_time_info(Path("unused-ffprobe"), video, probe)

    expected = datetime(2026, 10, 8, 20, 30, 49, 460000).astimezone(timezone.utc)
    assert value == expected.isoformat().replace("+00:00", "Z")
    assert source == "filename"


def test_embedded_creation_time_takes_precedence_over_filename(tmp_path: Path):
    video = tmp_path / "Minecraft 2026.10.08 - 20.30.49.46.DVR.mp4"
    video.write_bytes(b"video")
    probe = {"format": {"tags": {"creation_time": "2026-10-08T18:31:00Z"}}, "streams": []}

    value, source = recording_time_info(Path("unused-ffprobe"), video, probe)

    assert (value, source) == ("2026-10-08T18:31:00Z", "metadata")


def test_backfill_upgrades_existing_filesystem_time_from_filename_without_ffprobe(tmp_path: Path):
    database = tmp_path / "precuttool.sqlite"
    video = tmp_path / "Minecraft 2026.10.08 - 20.30.49.46.DVR.mp4"
    video.write_bytes(b"video")
    db = connect(database)
    try:
        db.execute("INSERT INTO projects(id, name) VALUES(2, 'Fixture')")
        db.execute(
            """INSERT INTO videos(project_id, path, sha256, size_bytes, duration, fps, width, height,
                   video_codec, audio_codec, recording_time_utc, recording_time_source)
               VALUES(2, ?, 'hash', 5, 95, 120, 1920, 1080, 'h264', 'aac',
                      '2026-10-10T10:00:00Z', 'filesystem')""",
            (str(video),),
        )
        with patch("bf_highlight.ingest.probe_media", side_effect=AssertionError("should not need ffprobe")):
            assert backfill_recording_times(db, Path("unused-ffprobe")) == 1
        row = db.execute("SELECT recording_time_utc, recording_time_source FROM videos WHERE id=1").fetchone()
        expected = datetime(2026, 10, 8, 20, 30, 49, 460000).astimezone(timezone.utc)
        assert tuple(row) == (expected.isoformat().replace("+00:00", "Z"), "filename")
    finally:
        db.close()


def test_review_startup_backfills_existing_videos_and_exposes_match_candidates(tmp_path: Path):
    database = tmp_path / "precuttool.sqlite"
    video = tmp_path / "Minecraft 2026.10.08 - 20.30.49.46.DVR.mp4"
    video.write_bytes(b"video")
    db = connect(database)
    expected_end = datetime(2026, 10, 8, 20, 30, 49, 460000).astimezone(timezone.utc)
    match_end = (expected_end - timedelta(seconds=3)).isoformat().replace("+00:00", "Z")
    try:
        db.execute(
            """INSERT INTO videos(project_id, path, sha256, size_bytes, duration, fps, width, height,
                   video_codec, audio_codec, recording_time_utc, recording_time_source)
               VALUES(1, ?, 'hash', 5, 95, 120, 1920, 1080, 'h264', 'aac',
                      '2026-10-10T10:00:00Z', 'filesystem')""",
            (str(video),),
        )
        upsert_blockfront_matches(db, [{
            "match_id": "fixture-match", "game": "DOM", "map": "Ursprung",
            "ended_at": match_end, "duration_seconds": 719, "result": "LOSS",
        }])
        db.commit()
    finally:
        db.close()

    config = {
        "_root": str(tmp_path),
        "paths": {"database": str(database), "export_json": str(tmp_path / "export.json"), "ffprobe": "unused-ffprobe"},
    }
    with TestClient(create_app(config)) as client:
        videos = client.get("/api/videos").json()

    assert len(videos) == 1
    assert videos[0]["recording_time_source"] == "filename"
    assert videos[0]["recording_time_utc"] == expected_end.isoformat().replace("+00:00", "Z")
    assert [candidate["match_id"] for candidate in videos[0]["match_candidates"]] == ["fixture-match"]
