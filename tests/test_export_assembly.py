import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from bf_highlight.db import add_highlight, connect, upsert_video
from bf_highlight.review.export_assembly import install_assembly_routes
from bf_highlight.review.layout_presets import install_layout_routes


def test_assembly_persists_order_and_uses_latest_trim(tmp_path):
    database = tmp_path / "assembly.sqlite"
    source = tmp_path / "source.mp4"
    source.touch()
    app = FastAPI()
    install_layout_routes(app, lambda: connect(database))
    install_assembly_routes(app, lambda: connect(database))
    db = connect(database)
    try:
        video_id = upsert_video(db, {
            "path": str(source), "sha256": "fixture", "size_bytes": 1, "duration": 30,
            "width": 1920, "height": 1080, "fps": 60, "video_codec": "h264", "audio_codec": "",
            "audio_channels": 0,
        })
        first = add_highlight(db, video_id, 2, 4)
        second = add_highlight(db, video_id, 8, 12)
        db.execute("UPDATE highlights SET kills_json=? WHERE id=?", (json.dumps([{"time": 9, "type": "kill"}]), second))
        db.commit()
    finally:
        db.close()
    box = {"x": 0, "y": 0, "width": 1, "height": 1}
    preset = {"name": "Portrait", "width": 1080, "height": 1920, "layers": [
        {"id": "m", "name": "MAIN", "role": "main", "source": box, "destination": box},
    ]}
    endpoint = "/api/projects/1/assembly"
    with TestClient(app) as client:
        layout = client.post("/api/layouts", json=preset).json()
        draft = {"items": [{"clip_id": clip_id, "preset_id": layout["id"], "preset_revision": 1}
                           for clip_id in (second, first)]}
        assert client.put(endpoint, json=draft).json()["revision"] == 1
        assert client.put(endpoint, json=draft).status_code == 409
        stored = client.get(endpoint).json()
        plan = client.post(endpoint + "/preflight", json=stored).json()
        assert [row["id"] for row in plan["items"]] == [second, first]
        assert [(row["first_frame"], row["end_frame"]) for row in plan["items"]] == [(0, 240), (240, 360)]
        assert plan["items"][0]["markers"] == []
        assert not plan["items"][0]["missing"]
        db = connect(database)
        try:
            with db:
                db.execute("UPDATE highlights SET end=11 WHERE id=?", (second,))
        finally:
            db.close()
        plan = client.post(endpoint + "/preflight", json={**stored, "markers": True}).json()
        assert plan["items"][0]["markers"] == [{"frame": 60, "type": "kill"}]
        assert plan["items"][1]["first_frame"] == 180
        assert client.post(endpoint + "/preflight", json={**stored, "fps": "1/0"}).status_code == 422
