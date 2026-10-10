from pathlib import Path

from fastapi.testclient import TestClient

from bf_highlight.db import connect, get_app_settings, save_app_settings
from bf_highlight.review.app import create_app


def test_desktop_entry_point_renders_the_real_workspace_document(tmp_path):
    config = {"_root": str(tmp_path), "paths": {"database": str(tmp_path / "profile.sqlite"), "export_json": str(tmp_path / "clips.json")}}
    with TestClient(create_app(config)) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")
        assert 'id="app"' in response.text
        assert '/static/workspaces.js' in response.text
        assert '/static/desktop.css' in response.text


def test_review_context_survives_service_restart_without_overwriting_other_settings(tmp_path):
    config = {"_root": str(tmp_path), "paths": {"database": str(tmp_path / "profile.sqlite"), "export_json": str(tmp_path / "clips.json")}}
    db = connect(Path(config["paths"]["database"]))
    save_app_settings(db, {"blockfront_player_uuid": "synthetic-player", "ui_scale": 1.25})
    db.close()
    context = {"workspace": "review", "projects": {"1": {"source": "Synthetic capture.mp4", "clipId": 7, "videos": {"Synthetic capture.mp4": {"clipId": 7, "time": 21.25}}, "sourceStateFilter": "new"}}}
    with TestClient(create_app(config)) as client:
        assert client.get("/api/ui-context").json() == {}
        assert client.post("/api/ui-context", json={"context": context}).status_code == 200
        assert client.post("/api/ui-context", json={"context": {"projects": "invalid"}}).status_code == 422
    with TestClient(create_app(config)) as client:
        assert client.get("/api/ui-context").json() == context
        settings = client.get("/api/settings").json()
        assert settings["blockfront_player_uuid"] == "synthetic-player"
        assert settings["ui_scale"] == 1.25
