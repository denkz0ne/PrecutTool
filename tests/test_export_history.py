import json

from bf_highlight.db import (
    add_highlight,
    connect,
    create_vegas_export_job,
    finish_vegas_export,
    recent_vegas_export_jobs,
    recover_interrupted_vegas_exports,
    set_review,
    upsert_video,
)


def _database(tmp_path):
    db = connect(tmp_path / "history.sqlite")
    video_id = upsert_video(db, {
        "path": str(tmp_path / "source.mp4"), "sha256": "export-history", "size_bytes": 100,
        "duration": 30.0, "fps": 60.0, "width": 1920, "height": 1080,
        "video_codec": "h264", "audio_codec": "aac", "audio_channels": 2,
    })
    clip_id = add_highlight(db, video_id, 4.0, 9.0, category="KILL", status="candidate", tags="kill hs")
    manifest = {"clips": [{"id": clip_id, "category": "KILL", "source_in": 4.0, "source_out": 9.0}]}
    return db, clip_id, manifest


def test_failed_export_is_recorded_without_marking_clips_used(tmp_path):
    db, clip_id, manifest = _database(tmp_path)
    try:
        job_id = create_vegas_export_job(db, 1, [clip_id], manifest, "failed.veg")
        finish_vegas_export(db, job_id, success=False, error="VEGAS did not save the project")

        job = recent_vegas_export_jobs(db, 1)[0]
        status = db.execute("SELECT status FROM highlights WHERE id = ?", (clip_id,)).fetchone()["status"]
        assert job["state"] == "failed"
        assert job["error"] == "VEGAS did not save the project"
        assert status == "candidate"
    finally:
        db.close()


def test_successful_export_history_is_immutable_when_clip_status_is_reversed(tmp_path):
    db, clip_id, manifest = _database(tmp_path)
    try:
        job_id = create_vegas_export_job(db, 1, [clip_id], manifest, "successful.veg")
        finish_vegas_export(db, job_id, success=True)
        set_review(db, clip_id, None, 4.0, 9.0, status="selected", tags="kill hs")

        jobs = recent_vegas_export_jobs(db, 1)
        assert len(jobs) == 1
        assert jobs[0]["state"] == "succeeded"
        assert jobs[0]["veg_path"] == "successful.veg"
        assert json.loads(jobs[0]["manifest_json"])["clips"][0]["category"] == "KILL"
        assert db.execute("SELECT status FROM highlights WHERE id = ?", (clip_id,)).fetchone()["status"] == "selected"

        db.close()
        reopened = connect(tmp_path / "history.sqlite")
        try:
            assert recent_vegas_export_jobs(reopened, 1)[0]["state"] == "succeeded"
        finally:
            reopened.close()
    finally:
        try:
            db.close()
        except Exception:
            pass


def test_export_left_started_by_process_crash_recovers_as_failed(tmp_path):
    db, clip_id, manifest = _database(tmp_path)
    try:
        create_vegas_export_job(db, 1, [clip_id], manifest, "interrupted.veg")
        assert recover_interrupted_vegas_exports(db) == 1
        job = recent_vegas_export_jobs(db, 1)[0]
        assert job["state"] == "failed"
        assert "stopped before confirming" in job["error"]
        assert db.execute("SELECT status FROM highlights WHERE id=?", (clip_id,)).fetchone()["status"] == "candidate"
    finally:
        db.close()
