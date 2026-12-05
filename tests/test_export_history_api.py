import json
import logging
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from bf_highlight.db import add_highlight, connect, save_app_settings, set_review, upsert_video
from bf_highlight.export import export_vegas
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
    Path(config["_root"], "source.mp4").write_bytes(b"test video")
    clip_id = add_highlight(db, video_id, 4.0, 9.0, category="KILL", status="candidate", tags="kill")
    db.close()
    return config, clip_id


def test_export_settings_merge_global_project_and_batch_override_precedence(tmp_path):
    config, clip_id = _export_profile(tmp_path)
    db = connect(Path(config["paths"]["database"]))
    try:
        save_app_settings(db, {"vegas_width":1920,"vegas_height":1080,"vegas_fps":60})
    finally:
        db.close()
    logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
    prepared = tmp_path / "prepared.json"
    prepared.write_text(json.dumps({"clips": []}), encoding="utf-8")
    project = {"name":"Acceptance","settings":{"vegas_width":720,"vegas_fps":30}}
    batch = {"vegas_width":None,"vegas_height":1280,"vegas_fps":None}
    try:
        with patch("bf_highlight.review.app.prepare_vegas_media", return_value=prepared), patch("bf_highlight.review.app.export_vegas", wraps=export_vegas) as exporter:
            with TestClient(create_app(config)) as client:
                assert client.post("/api/projects/1", json=project).status_code == 200
                preflight = client.post("/api/projects/1/export/preflight", json={"highlight_ids":[clip_id],"settings":batch}).json()
                assert preflight["ok"]
                assert preflight["settings"] == {"vegas_width":720,"vegas_height":1280,"vegas_fps":30.0,"slow_motion_high_fps":True}
                assert exporter.call_args.kwargs["project_settings"] == preflight["settings"]
                changed = client.post("/api/projects/1/export/vegas", json={"highlight_ids":[clip_id],"preflight_token":preflight["preflight_token"],"settings":{"vegas_width":1080}})
                assert changed.status_code == 400
                client.delete(f"/api/projects/1/export/preflight/{preflight['preflight_token']}")
    finally:
        for handler in list(logger.handlers):
            if getattr(handler, "baseFilename", None) == str(tmp_path / "logs" / "detection.log"):
                logger.removeHandler(handler)
                handler.close()


def test_failed_vegas_launch_is_audited_and_does_not_mark_clip_used(tmp_path):
    config, clip_id = _export_profile(tmp_path)
    logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
    prepared = tmp_path / "prepared.json"
    prepared.write_text(json.dumps({"clips": []}), encoding="utf-8")
    with patch("bf_highlight.review.app.prepare_vegas_media", return_value=prepared), patch("bf_highlight.review.app.launch_vegas_bridge", side_effect=RuntimeError("VEGAS launch failed")):
        with TestClient(create_app(config)) as client:
            preflight = client.post("/api/projects/1/export/preflight", json={"highlight_ids": [clip_id]}).json()
            result = client.post("/api/projects/1/export/vegas", json={"highlight_ids": [clip_id], "preflight_token": preflight["preflight_token"]})
            history = client.get("/api/projects/1/export/history").json()
    assert result.status_code == 500
    assert len(history) == 1
    assert history[0]["state"] == "failed"
    assert history[0]["error"] == "VEGAS launch failed"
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
            preflight = client.post("/api/projects/1/export/preflight", json={"highlight_ids": [clip_id, second_clip_id]}).json()
            result = client.post("/api/projects/1/export/vegas", json={"highlight_ids": [clip_id, second_clip_id], "preflight_token": preflight["preflight_token"]})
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
            preflight = client.post("/api/projects/1/export/preflight", json={"highlight_ids": [clip_id, second_clip_id]}).json()
            repeated = client.post("/api/projects/1/export/vegas", json={"highlight_ids": [clip_id, second_clip_id], "preflight_token": preflight["preflight_token"]})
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
            result = client.post("/api/projects/1/export/preflight", json={"highlight_ids": [clip_id]})
            history = client.get("/api/projects/1/export/history").json()
    assert result.status_code == 200
    assert result.json()["issues"][0]["reason"] == "target_collision"
    assert history == []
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


def test_export_preflight_reports_missing_sources_without_creating_history_or_marking_used(tmp_path):
    config, clip_id = _export_profile(tmp_path)
    Path(config["_root"], "source.mp4").unlink()

    with TestClient(create_app(config)) as client:
        result = client.post("/api/projects/1/export/preflight", json={"highlight_ids": [clip_id]})
        history = client.get("/api/projects/1/export/history").json()

    assert result.status_code == 200
    assert result.json()["ok"] is False
    assert result.json()["issues"] == [{"clip_id": clip_id, "reason": "missing_source", "message": "Source media is missing."}]
    assert history == []
    db = connect(Path(config["paths"]["database"]))
    try:
        assert db.execute("SELECT status FROM highlights WHERE id=?", (clip_id,)).fetchone()["status"] == "candidate"
    finally:
        db.close()


def test_export_preflight_reports_media_preparation_failure_without_creating_history(tmp_path):
    config, clip_id = _export_profile(tmp_path)
    with patch("bf_highlight.review.app.prepare_vegas_media", side_effect=RuntimeError("Unsupported source codec")):
        with TestClient(create_app(config)) as client:
            result = client.post("/api/projects/1/export/preflight", json={"highlight_ids": [clip_id]})
            history = client.get("/api/projects/1/export/history").json()

    assert result.status_code == 200
    assert result.json()["ok"] is False
    assert result.json()["issues"] == [{"clip_id": clip_id, "reason": "media_preparation_failed", "message": "Unsupported source codec"}]
    assert history == []
    db = connect(Path(config["paths"]["database"]))
    try:
        assert db.execute("SELECT status FROM highlights WHERE id=?", (clip_id,)).fetchone()["status"] == "candidate"
    finally:
        db.close()


def test_export_preflight_identifies_unpreparable_clip_in_a_multi_clip_batch(tmp_path):
    config, first_clip_id = _export_profile(tmp_path)
    db = connect(Path(config["paths"]["database"]))
    try:
        video_id = int(db.execute("SELECT video_id FROM highlights WHERE id=?", (first_clip_id,)).fetchone()["video_id"])
        failed_clip_id = add_highlight(db, video_id, 12.0, 17.0, category="HEADSHOT", status="selected")
    finally:
        db.close()

    def prepare(_ffmpeg, manifest_path, output_dir):
        payload = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
        if len(payload["clips"]) > 1 or payload["clips"][0]["source_in"] == 12.0:
            raise RuntimeError("The selected clip cannot be decoded.")
        return tmp_path / "prepared.json"

    with patch("bf_highlight.review.app.prepare_vegas_media", side_effect=prepare):
        with TestClient(create_app(config)) as client:
            result = client.post("/api/projects/1/export/preflight", json={"highlight_ids": [first_clip_id, failed_clip_id]})

    assert result.status_code == 200
    assert result.json()["ok"] is False
    assert result.json()["valid_ids"] == [first_clip_id]
    assert result.json()["issues"] == [{"clip_id": failed_clip_id, "reason": "media_preparation_failed", "message": "The selected clip cannot be decoded."}]


def test_export_preflight_detects_target_collision_without_touching_existing_veg(tmp_path):
    config, clip_id = _export_profile(tmp_path)
    existing = tmp_path / "exports" / "Acceptance_export_1.veg"
    existing.parent.mkdir(parents=True)
    existing.write_bytes(b"existing VEGAS project")
    with patch("bf_highlight.review.app.prepare_vegas_media") as prepare:
        with TestClient(create_app(config)) as client:
            result = client.post("/api/projects/1/export/preflight", json={"highlight_ids": [clip_id]})
            history = client.get("/api/projects/1/export/history").json()

    assert result.status_code == 200
    assert result.json()["ok"] is False
    assert result.json()["issues"] == [{"clip_id": None, "reason": "target_collision", "message": "The VEGAS project target already exists; the existing file was left untouched."}]
    assert history == []
    assert existing.read_bytes() == b"existing VEGAS project"
    prepare.assert_not_called()


def test_successful_preflight_creates_reusable_stage_without_marking_used(tmp_path):
    config, clip_id = _export_profile(tmp_path)
    prepared = tmp_path / "staged" / "prepared.json"
    prepared.parent.mkdir()
    prepared.write_text(json.dumps({"clips": []}), encoding="utf-8")
    with patch("bf_highlight.review.app.prepare_vegas_media", return_value=prepared):
        with TestClient(create_app(config)) as client:
            result = client.post("/api/projects/1/export/preflight", json={"highlight_ids": [clip_id]})
            history = client.get("/api/projects/1/export/history").json()

    assert result.status_code == 200
    assert result.json()["ok"] is True
    assert result.json()["clip_ids"] == [clip_id]
    assert result.json()["veg_path"].endswith("Acceptance_export_1.veg")
    assert result.json()["preflight_token"]
    assert history == []
    db = connect(Path(config["paths"]["database"]))
    try:
        assert db.execute("SELECT status FROM highlights WHERE id=?", (clip_id,)).fetchone()["status"] == "candidate"
    finally:
        db.close()


def test_export_preflight_cancel_discards_staged_media_and_keeps_clip_status(tmp_path):
    config, clip_id = _export_profile(tmp_path)
    staged_path = tmp_path / "staged" / "prepared.json"
    staged_path.parent.mkdir()
    staged_path.write_text(json.dumps({"clips": []}), encoding="utf-8")
    with patch("bf_highlight.review.app.prepare_vegas_media", return_value=staged_path):
        with TestClient(create_app(config)) as client:
            preflight = client.post("/api/projects/1/export/preflight", json={"highlight_ids": [clip_id]}).json()
            cancelled = client.delete(f"/api/projects/1/export/preflight/{preflight['preflight_token']}")
            result = client.post("/api/projects/1/export/vegas", json={"highlight_ids": [clip_id], "preflight_token": preflight["preflight_token"]})
    assert cancelled.status_code == 200
    assert result.status_code == 400
    db = connect(Path(config["paths"]["database"]))
    try:
        assert db.execute("SELECT status FROM highlights WHERE id=?", (clip_id,)).fetchone()["status"] == "candidate"
        assert db.execute("SELECT COUNT(*) FROM vegas_export_jobs").fetchone()[0] == 0
    finally:
        db.close()


def test_export_rejects_clip_edits_made_after_preflight(tmp_path):
    config, clip_id = _export_profile(tmp_path)
    prepared = tmp_path / "prepared.json"
    prepared.write_text(json.dumps({"clips": []}), encoding="utf-8")
    with patch("bf_highlight.review.app.prepare_vegas_media", return_value=prepared):
        with TestClient(create_app(config)) as client:
            preflight = client.post("/api/projects/1/export/preflight", json={"highlight_ids": [clip_id]}).json()
            db = connect(Path(config["paths"]["database"]))
            try:
                set_review(db, clip_id, None, 4.0, 9.0, status="candidate", tags="edited")
            finally:
                db.close()
            result = client.post("/api/projects/1/export/vegas", json={"highlight_ids": [clip_id], "preflight_token": preflight["preflight_token"]})
            history = client.get("/api/projects/1/export/history").json()
    assert result.status_code == 409
    assert "changed after preflight" in result.json()["error"]
    assert history == []


def test_project_work_folder_controls_export_and_preserves_legacy_destinations(tmp_path):
    config, clip_id = _export_profile(tmp_path)
    prepared = tmp_path / "prepared.json"
    prepared.write_text(json.dumps({"clips": []}), encoding="utf-8")
    root = tmp_path / "work"
    request = {"highlight_ids": [clip_id]}
    with patch("bf_highlight.review.app.prepare_vegas_media", return_value=prepared), patch(
        "bf_highlight.review.app.launch_vegas_bridge", return_value=["vegas"]
    ):
        with TestClient(create_app(config)) as client:
            response = client.post("/api/projects/1", json={"name": "Acceptance", "work_dir": str(root)})
            assert response.status_code == 200
            before = client.get("/api/projects").json()[0]["effective_paths"]
            assert before["export_dir"] == str(tmp_path / "exports")
            assert before["vegas_json"] == str(tmp_path / "vegas.json")
            response = client.post("/api/projects/1", json={
                "name": "Acceptance", "export_dir": "exports", "vegas_json": "state/vegas.json",
                "vegas_project_path": "edit/project.veg", "render_dirs": "renders",
            })
            assert response.status_code == 200
            paths = client.get("/api/projects").json()[0]["effective_paths"]
            assert paths["export_dir"] == str(root / "exports")
            assert paths["vegas_project_path"] == str(root / "edit" / "project.veg")
            assert paths["render_dirs"] == [str(root / "renders")]
            preflight = client.post("/api/projects/1/export/preflight", json=request).json()
            assert preflight["ok"]
            assert Path(preflight["veg_path"]).parent == root / "exports"
            response = client.post("/api/projects/1/export/vegas", json={
                **request, "preflight_token": preflight["preflight_token"],
            })
            assert response.status_code == 200, response.text
            assert Path(paths["vegas_json"]).is_file()
            assert not (tmp_path / "vegas.json").exists()


def test_changed_project_destinations_invalidate_export_preflight(tmp_path):
    config, clip_id = _export_profile(tmp_path)
    prepared = tmp_path / "prepared.json"
    prepared.write_text(json.dumps({"clips": []}), encoding="utf-8")
    request = {"highlight_ids": [clip_id]}
    with patch("bf_highlight.review.app.prepare_vegas_media", return_value=prepared):
        with TestClient(create_app(config)) as client:
            preflight = client.post("/api/projects/1/export/preflight", json=request).json()
            assert preflight["ok"]
            assert client.post("/api/projects/1", json={"name": "Acceptance", "vegas_json": "other.json"}).status_code == 200
            response = client.post("/api/projects/1/export/vegas", json={
                **request, "preflight_token": preflight["preflight_token"],
            })
            assert response.status_code == 409
            assert not Path(client.get("/api/projects").json()[0]["effective_paths"]["vegas_json"]).exists()
