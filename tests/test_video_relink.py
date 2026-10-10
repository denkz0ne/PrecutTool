import hashlib
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from bf_highlight.db import add_highlight, connect, upsert_video
from bf_highlight.review.app import create_app


def _profile(root: Path):
    config = {
        "_root": str(root),
        "paths": {
            "database": str(root / "profile.sqlite"),
            "export_json": str(root / "master.json"),
            "ffprobe": str(root / "ffprobe.exe"),
        },
    }
    missing = root / "moved" / "original.mp4"
    replacement = root / "new-location" / "original.mp4"
    replacement.parent.mkdir(parents=True)
    content = b"stable source media fixture"
    replacement.write_bytes(content)
    db = connect(Path(config["paths"]["database"]))
    video_id = upsert_video(db, {
        "project_id": 1,
        "path": str(missing),
        "sha256": hashlib.sha256(content).hexdigest(),
        "size_bytes": len(content),
        "duration": 30.0,
        "fps": 60.0,
        "width": 1920,
        "height": 1080,
        "video_codec": "h264",
        "audio_codec": "aac",
        "audio_channels": 2,
    })
    clip_id = add_highlight(db, video_id, 4.0, 9.0, category="KILL", status="selected", tags="manual")
    db.close()
    return config, missing, replacement, content, video_id, clip_id


def test_missing_video_can_relink_only_to_the_same_content_without_losing_review_data(tmp_path):
    config, missing, replacement, _content, video_id, clip_id = _profile(tmp_path)
    with TestClient(create_app(config)) as client:
        before = next(video for video in client.get("/api/videos").json() if video["id"] == video_id)
        result = client.post(f"/api/videos/{video_id}/relink", json={"path": str(replacement)})
        after = next(video for video in client.get("/api/videos").json() if video["id"] == video_id)

    assert before["missing"] is True
    assert result.status_code == 200
    assert result.json()["path"] == str(replacement.resolve())
    assert after["missing"] is False
    db = connect(Path(config["paths"]["database"]))
    try:
        video = db.execute("SELECT path FROM videos WHERE id=?", (video_id,)).fetchone()
        clip = db.execute("SELECT start, end, status, tags FROM highlights WHERE id=?", (clip_id,)).fetchone()
        assert video["path"] == str(replacement.resolve())
        assert (clip["start"], clip["end"], clip["status"], clip["tags"]) == (4.0, 9.0, "selected", "manual")
    finally:
        db.close()
    assert not missing.exists()


def test_video_relink_rejects_different_content_without_changing_the_record(tmp_path):
    config, missing, _replacement, _content, video_id, _clip_id = _profile(tmp_path)
    wrong = tmp_path / "new-location" / "wrong.mp4"
    wrong.write_bytes(b"a different recording")
    with TestClient(create_app(config)) as client:
        result = client.post(f"/api/videos/{video_id}/relink", json={"path": str(wrong)})

    assert result.status_code == 409
    assert "does not match" in result.json()["detail"]
    db = connect(Path(config["paths"]["database"]))
    try:
        assert db.execute("SELECT path FROM videos WHERE id=?", (video_id,)).fetchone()["path"] == str(missing)
    finally:
        db.close()


def test_video_relink_refuses_to_replace_a_source_that_still_exists(tmp_path):
    config, missing, replacement, content, video_id, _clip_id = _profile(tmp_path)
    missing.parent.mkdir(parents=True)
    missing.write_bytes(content)
    with TestClient(create_app(config)) as client:
        result = client.post(f"/api/videos/{video_id}/relink", json={"path": str(replacement)})

    assert result.status_code == 409
    assert "still available" in result.json()["detail"]
    db = connect(Path(config["paths"]["database"]))
    try:
        assert db.execute("SELECT path FROM videos WHERE id=?", (video_id,)).fetchone()["path"] == str(missing)
    finally:
        db.close()


def test_video_relink_picker_returns_a_user_selected_path_without_modifying_media(tmp_path):
    config, _missing, replacement, content, _video_id, _clip_id = _profile(tmp_path)
    before = hashlib.sha256(replacement.read_bytes()).hexdigest()
    with patch("bf_highlight.review.app.choose_video_file", return_value=replacement):
        with TestClient(create_app(config)) as client:
            result = client.post("/api/system/browse-video")

    assert result.status_code == 200
    assert result.json()["path"] == str(replacement)
    assert hashlib.sha256(replacement.read_bytes()).hexdigest() == before
    assert replacement.read_bytes() == content
