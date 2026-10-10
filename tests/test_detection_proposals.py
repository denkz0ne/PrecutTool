from pathlib import Path

from fastapi.testclient import TestClient

from bf_highlight.db import add_highlight, connect, save_detection_proposal, upsert_video
from bf_highlight.review.app import create_app


def test_accepting_redetection_proposal_creates_draft_clips_and_keeps_manual_review(tmp_path):
    config = {
        "_root": str(tmp_path),
        "paths": {
            "database": str(tmp_path / "profile.sqlite"),
            "export_json": str(tmp_path / "highlights.json"),
        },
    }
    db = connect(Path(config["paths"]["database"]))
    video_id = upsert_video(db, {
        "project_id": 1,
        "path": str(tmp_path / "source.mp4"),
        "sha256": "source",
        "size_bytes": 1,
        "duration": 30.0,
        "fps": 120.0,
        "width": 1920,
        "height": 1080,
        "video_codec": "h264",
        "audio_codec": "aac",
        "audio_channels": 2,
    })
    manual_clip_id = add_highlight(db, video_id, 1.0, 4.0, category="MY CLIP", status="selected", tags="manual", notes="keep me")
    proposal_id = save_detection_proposal(db, video_id, "test", [
        {"timestamp": 15.0, "event_type": "headshot", "confidence": 0.91, "signals": {"tags": ["headshot", "kill"]}},
    ], [{
        "start": 5.0,
        "end": 18.0,
        "category": "Storm - headshot - 2026-10-08 20-23-34",
        "status": "draft",
        "tags": "headshot, kill",
        "notes": "AUTO_SCORE: headshot",
        "confidence": 0.91,
        "kills": [{"time": 15.0, "type": "headshot", "confidence": 0.91}],
    }])
    db.close()

    with TestClient(create_app(config)) as client:
        response = client.post(f"/api/videos/{video_id}/detection-proposals/{proposal_id}/apply")
        duplicate = client.post(f"/api/videos/{video_id}/detection-proposals/{proposal_id}/apply")

    assert response.status_code == 200
    assert response.json() == {"ok": True, "events_added": 1, "clips_added": 1}
    assert duplicate.status_code == 409
    db = connect(Path(config["paths"]["database"]))
    try:
        manual = db.execute("SELECT start, end, category, status, tags, notes FROM highlights WHERE id=?", (manual_clip_id,)).fetchone()
        assert tuple(manual) == (1.0, 4.0, "MY CLIP", "selected", "manual", "keep me")
        clips = db.execute("SELECT start, end, category, status, tags, notes, confidence, kills_json FROM highlights WHERE video_id=? ORDER BY start", (video_id,)).fetchall()
        assert len(clips) == 2
        assert tuple(clips[1][:7]) == (5.0, 18.0, "Storm - headshot - 2026-10-08 20-23-34", "draft", "headshot, kill", "AUTO_SCORE: headshot", 0.91)
        assert '"type": "headshot"' in clips[1][7]
        event = db.execute("SELECT timestamp, event_type, confidence FROM events WHERE video_id=?", (video_id,)).fetchone()
        assert tuple(event) == (15.0, "headshot", 0.91)
        status = db.execute("SELECT status FROM detection_proposals WHERE id=?", (proposal_id,)).fetchone()[0]
        assert status == "applied"
    finally:
        db.close()
