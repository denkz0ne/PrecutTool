import json
from bf_highlight.vegas_bridge import write_vegas_manifest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from bf_highlight.db import add_highlight, connect, upsert_video
from bf_highlight.review.export_assembly import AssemblyDraft, install_assembly_routes, manifest_signature, resolve_assembly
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
        trim = {"start": 8, "end": 11, "expected_start": 8, "expected_end": 12}
        trim_url = endpoint + f"/clips/{second}/trim"
        updated = client.patch(trim_url, json=trim)
        assert updated.status_code == 200, updated.text
        assert updated.json() == {"id": second, "start": 8.0, "end": 11.0}
        assert client.patch(trim_url, json=trim).status_code == 409
        assert client.patch(trim_url, json={**trim, "expected_end": 11, "end": 31}).status_code == 422
        plan = client.post(endpoint + "/preflight", json={**stored, "markers": True}).json()
        assert plan["items"][0]["markers"] == [{"frame": 60, "type": "kill"}]
        assert plan["items"][1]["first_frame"] == 180
        assert client.post(endpoint + "/preflight", json={**stored, "fps": "1/0"}).status_code == 422

def test_assembly_manifest_uses_verified_order_and_exact_geometry(tmp_path):
    database = tmp_path / "manifest.sqlite"
    source = tmp_path / "source.mp4"
    source.write_bytes(b"fixture")
    app = FastAPI()
    install_layout_routes(app, lambda: connect(database))
    install_assembly_routes(app, lambda: connect(database))
    db = connect(database)
    try:
        video_id = upsert_video(db, {
            "path": str(source), "sha256": "fixture", "size_bytes": 7, "duration": 30,
            "width": 1920, "height": 1080, "fps": 60, "video_codec": "h264",
            "audio_codec": "", "audio_channels": 0,
        })
        clip_id = add_highlight(db, video_id, 8, 12)
        with db:
            db.execute("UPDATE highlights SET kills_json=? WHERE id=?",
                       (json.dumps([{"time": 9, "type": "kill"}]), clip_id))
        box = {"x": 0, "y": 0, "width": 1, "height": 1}
        preset = {"name": "Portrait", "width": 1080, "height": 1920, "layers": [
            {"id": "m", "name": "MAIN", "role": "main", "source": box, "destination": box},
            {"id": "hud", "name": "HUD", "role": "overlay", "fit": "stretch",
             "source": {"x": 0.25, "y": 0, "width": 0.25, "height": 0.25},
             "destination": {"x": -0.1, "y": 0.1, "width": 0.5, "height": 0.2}},
            {"id": "detail", "name": "Detail", "role": "overlay", "fit": "contain",
             "source": {"x": 0.5, "y": 0.5, "width": 0.5, "height": 0.25},
             "destination": {"x": 0.5, "y": 0.5, "width": 0.5, "height": 0.2}},
            {"id": "hidden", "name": "Hidden", "role": "overlay", "enabled": False,
             "locked": True, "source": box, "destination": box},
        ]}
        with TestClient(app) as client:
            response = client.post("/api/layouts", json=preset)
            assert response.status_code == 201, response.text
            layout = response.json()
            body = {"items": [{"clip_id": clip_id, "preset_id": layout["id"], "preset_revision": 1}],
                    "markers": True}
            preview = client.post("/api/projects/1/assembly/preflight", json=body)
            assert preview.status_code == 200, preview.text
            draft = AssemblyDraft.model_validate(body)
            manifest = resolve_assembly(db, 1, draft, include_manifest=True)
            assert preview.json()["plan_id"] == manifest_signature(manifest)
            clip = manifest["clips"][0]
            assert clip["timeline_start"] == 0 and clip["timeline_end"] == 4
            assert clip["source"] == str(source)
            assert [layer["id"] for layer in clip["layers"]] == ["m", "hud", "detail"]
            assert clip["layers"][0]["source"]["width"] == 1920
            assert clip["layers"][0]["destination"]["width"] == 1080
            assert clip["layers"][1]["source"] == {"x": 480, "y": 0, "width": 480, "height": 270}
            assert clip["layers"][1]["destination"]["x"] == -108
            assert preview.json()["items"][0]["layers"][1]["destination"]["x"] == 0
            path = tmp_path / "native.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            rows = write_vegas_manifest(path).read_text(encoding="utf-8").splitlines()
            assert sum(row.startswith("CLIP\t") for row in rows) == 1
            track_slots = [int(row.split("\t")[-1]) for row in rows if row.startswith("LAYER\t0\t")]
            assert track_slots == [layer["track_slot"] for layer in clip["layers"]]
            assert track_slots[0] == 0
            assert track_slots == sorted(set(track_slots))
            assert any(row.startswith("MARKER\t0\t1.0\t9.0\t") for row in rows)
            source.write_bytes(b"replaced fixture")
            assert manifest_signature(resolve_assembly(db, 1, draft, include_manifest=True)) != preview.json()["plan_id"]
    finally:
        db.close()
