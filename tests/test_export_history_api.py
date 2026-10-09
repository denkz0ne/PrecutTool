import json
import logging
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from bf_highlight.db import add_highlight, connect, set_review, upsert_video
from bf_highlight.review.app import create_app


def _export_profile(root: Path):
    config = {
        "_root": str(root),
        "paths": {
            "database": str(root / "profile.sqlite"),
            "export_json": str(root / "master.json"),
            "ffmpeg": str(root / "ffmpeg.exe"),
        },
    }
    db = connect(Path(config["paths"]["database"]))
    db.execute("UPDATE projects SET name='Acceptance', export_dir=?, vegas_json=? WHERE id=1", (str(root / "exports"), str(root / "vegas.json")))
    video_id = upsert_video(db, {
        "path": str(root / "source.mp4"), "sha256": "export-api", "size_bytes": 123,
        "duration": 30.0, "fps": 60.0, "width": 1920, "height": 1080,
        "video_codec": "h264", "audio_codec": "aac", "audio_channels": 2,
    })
    clip_id = add_highlight(db, video_id, 4.0, 9.0, category="KILL", status="candidate", tags="kill")
    db.close()
    return config, clip_id


def test_failed_vegas_export_is_audited_and_does_not_mark_clip_used(tmp_path):
    config, clip_id = _export_profile(tmp_path)
    logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
    with patch("bf_highlight.review.app.prepare_vegas_media", side_effect=RuntimeError("FFmpeg preparation failed")):
        with TestClient(create_app(config)) as client:
            result = client.post("/api/projects/1/export/vegas", json={"highlight_ids": [clip_id]})
            history = client.get("/api/projects/1/export/history").json()
    assert result.status_code == 500
    assert len(history) == 1
    assert history[0]["state"] == "failed"
    assert history[0]["error"] == "FFmpeg preparation failed"
    db = connect(Path(config["paths"]["database"]))
    try:
        assert db.execute("SELECT status FROM highlights WHERE id=?", (clip_id,)).fetchone()["status"] == "candidate"
    finally:
        db.close()
    for handler in list(logger.handlers):
        if getattr(handler, "baseFilename", "") == str(tmp_path / "logs" / "detection.log"):
            logger.removeHandler(handler)
            handler.close()


def test_successful_vegas_export_is_audited_and_manual_status_reversal_keeps_history(tmp_path):
    config, clip_id = _export_profile(tmp_path)
    db = connect(Path(config["paths"]["database"]))
    try:
        video_id = int(db.execute("SELECT video_id FROM highlights WHERE id=?", (clip_id,)).fetchone()["video_id"])
        second_clip_id = add_highlight(db, video_id, 12.0, 17.0, category="HEADSHOT", status="draft", tags="headshot")
    finally:
        db.close()
    prepared = tmp_path / "vegas_media" / "prepared-a" / "prepared.json"
    prepared.parent.mkdir(parents=True)
    prepared.write_text(json.dumps({"clips": []}), encoding="utf-8")
    logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
    with patch("bf_highlight.review.app.prepare_vegas_media", return_value=prepared), patch("bf_highlight.review.app.launch_vegas_bridge", return_value=["vegas", "-SCRIPT"]):
        with TestClient(create_app(config)) as client:
            result = client.post("/api/projects/1/export/vegas", json={"highlight_ids": [clip_id, second_clip_id]})
            history = client.get("/api/projects/1/export/history").json()
    assert result.status_code == 200
    assert result.json()["marked_used"] == 2
    assert len(history) == 1
    assert history[0]["state"] == "succeeded"
    assert history[0]["clip_ids"] == [clip_id, second_clip_id]
    assert history[0]["veg_path"].endswith("_export_1.veg")
    assert history[0]["manifest"]["clips"][0]["source_in"] == 4.0
    assert len(history[0]["manifest"]["clips"]) == 2
    db = connect(Path(config["paths"]["database"]))
    try:
        set_review(db, clip_id, None, 4.0, 9.0, status="selected", tags="kill")
        assert db.execute("SELECT status FROM highlights WHERE id=?", (clip_id,)).fetchone()["status"] == "selected"
        assert db.execute("SELECT status FROM highlights WHERE id=?", (second_clip_id,)).fetchone()["status"] == "used"
        assert db.execute("SELECT state FROM vegas_export_jobs").fetchone()["state"] == "succeeded"
    finally:
        db.close()
    with patch("bf_highlight.review.app.prepare_vegas_media", return_value=prepared), patch("bf_highlight.review.app.launch_vegas_bridge", return_value=["vegas", "-SCRIPT"]):
        with TestClient(create_app(config)) as client:
            repeated = client.post("/api/projects/1/export/vegas", json={"highlight_ids": [clip_id, second_clip_id]})
            history_after_repeat = client.get("/api/projects/1/export/history").json()
    assert repeated.status_code == 200
    assert repeated.json()["marked_used"] == 2
    assert len(history_after_repeat) == 2
    assert history_after_repeat[0]["veg_path"] != history_after_repeat[1]["veg_path"]
    assert history_after_repeat[0]["veg_path"].endswith("_export_2.veg")
    for handler in list(logger.handlers):
        if getattr(handler, "baseFilename", "") == str(tmp_path / "logs" / "detection.log"):
            logger.removeHandler(handler)
            handler.close()


def test_export_refuses_to_overwrite_an_existing_veg_project(tmp_path):
    config, clip_id = _export_profile(tmp_path)
    existing = tmp_path / "exports" / "Acceptance_export_1.veg"
    existing.parent.mkdir(parents=True)
    existing.write_bytes(b"pre-existing project")
    logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
    with patch("bf_highlight.review.app.prepare_vegas_media") as prepare, patch("bf_highlight.review.app.launch_vegas_bridge") as launch:
        with TestClient(create_app(config)) as client:
            result = client.post("/api/projects/1/export/vegas", json={"highlight_ids": [clip_id]})
            history = client.get("/api/projects/1/export/history").json()
    assert result.status_code == 500
    assert result.json()["error"] == "The VEGAS project target already exists; the existing file was left untouched."
    assert len(history) == 1 and history[0]["state"] == "failed"
    assert existing.read_bytes() == b"pre-existing project"
    prepare.assert_not_called()
    launch.assert_not_called()
    db = connect(Path(config["paths"]["database"]))
    try:
        assert db.execute("SELECT status FROM highlights WHERE id=?", (clip_id,)).fetchone()["status"] == "candidate"
    finally:
        db.close()
    for handler in list(logger.handlers):
        if getattr(handler, "baseFilename", "") == str(tmp_path / "logs" / "detection.log"):
            logger.removeHandler(handler)
            handler.close()
