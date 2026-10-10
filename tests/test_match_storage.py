from pathlib import Path

from bf_highlight.db import (
    connect, get_blockfront_match_sync, list_blockfront_matches, set_video_match,
    update_blockfront_match_sync, upsert_blockfront_matches,
)


def test_match_archive_upsert_is_idempotent_and_empty_sync_does_not_delete_history(tmp_path: Path):
    db = connect(tmp_path / "matches.sqlite")
    try:
        match = {"match_id": "abc", "map": "Ardennes", "ended_at": "2026-10-10T12:00:00Z"}
        assert upsert_blockfront_matches(db, [match]) == 1
        assert upsert_blockfront_matches(db, [match]) == 1
        assert upsert_blockfront_matches(db, []) == 0
        assert list_blockfront_matches(db) == [match]
    finally:
        db.close()


def test_failed_sync_keeps_last_success_and_confirmed_video_metadata(tmp_path: Path):
    db = connect(tmp_path / "matches.sqlite")
    try:
        db.execute("INSERT INTO videos(path, sha256, size_bytes, duration, fps, width, height, video_codec, audio_codec) VALUES('synthetic.mp4', 'x', 1, 60, 60, 1920, 1080, 'h264', 'aac')")
        db.commit()
        upsert_blockfront_matches(db, [{"match_id": "abc", "map": "Ardennes", "ended_at": "2026-10-10T12:00:00Z"}])
        update_blockfront_match_sync(db, "success", fetched_count=1)
        set_video_match(db, 1, {"match_id": "abc", "map": "Ardennes"})
        last_success = get_blockfront_match_sync(db)["last_success_at"]
        update_blockfront_match_sync(db, "failed", "offline")
        assert get_blockfront_match_sync(db)["last_success_at"] == last_success
        assert db.execute("SELECT blockfront_match_id, match_snapshot_json FROM videos WHERE id=1").fetchone()["blockfront_match_id"] == "abc"
    finally:
        db.close()
