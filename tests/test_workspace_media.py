from pathlib import Path

from fastapi.testclient import TestClient

from bf_highlight.db import connect, replace_events, upsert_video
from bf_highlight.review.app import create_app


def test_source_timeline_returns_each_event_without_changing_recording(tmp_path):
    config = {"_root": str(tmp_path), "paths": {"database": str(tmp_path / "profile.sqlite"), "export_json": str(tmp_path / "clips.json")}}
    db = connect(Path(config["paths"]["database"]))
    video_id = upsert_video(db, {"path": str(tmp_path / "missing.mp4"), "sha256": "synthetic", "size_bytes": 1, "duration": 90, "fps": 120, "width": 1920, "height": 1080, "video_codec": "h264", "audio_codec": "aac", "audio_channels": 2})
    events = [{"timestamp": time, "event_type": kind, "confidence": 0.9, "signals": {"tags": [kind]}} for time, kind in [(12.0, "kill"), (13.0, "kill"), (13.0, "headshot"), (60.0, "death")]]
    replace_events(db, video_id, events)
    before = [tuple(row) for row in db.execute("SELECT * FROM events")]
    db.close()
    with TestClient(create_app(config)) as client:
        response = client.get(f"/api/videos/{video_id}/events")
        assert response.status_code == 200
        assert [(event["timestamp"], event["event_type"]) for event in response.json()] == [(12.0, "kill"), (13.0, "kill"), (13.0, "headshot"), (60.0, "death")]
        assert client.get(f"/api/videos/{video_id}/thumbnail?time=0").status_code == 404
        assert client.get(f"/api/videos/{video_id}/thumbnail?time=-1").status_code == 422
        assert client.get("/api/videos/999/events").status_code == 404
    db = connect(Path(config["paths"]["database"]))
    assert [tuple(row) for row in db.execute("SELECT * FROM events")] == before
    db.close()
