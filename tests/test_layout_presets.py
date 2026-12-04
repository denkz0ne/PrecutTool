import copy

from fastapi import FastAPI
from fastapi.testclient import TestClient

from bf_highlight.db import connect
from bf_highlight.review.layout_presets import install_layout_routes


def test_preset_revisions_and_main_background(tmp_path):
    database = tmp_path / "layout.sqlite"
    app = FastAPI()
    install_layout_routes(app, lambda: connect(database))
    preset = {
        "name": "Portrait", "width": 1080, "height": 1920, "background": "main_fill",
        "layers": [{
            "id": "main", "role": "main", "name": "MAIN",
            "source": {"x": 0.1, "y": 0.1, "width": 0.6, "height": 0.6},
            "destination": {"x": 0.1, "y": 0.2, "width": 0.8, "height": 0.4},
        }],
    }
    with TestClient(app) as client:
        response = client.post("/api/layouts", json=preset)
        assert response.status_code == 201, response.text
        layout = response.json()
        endpoint = f'/api/layouts/{layout["id"]}'
        preview = {"source_width": 1920, "source_height": 1080, "preset": preset}
        before = client.post("/api/layouts/preview", json=preview).json()
        edit = copy.deepcopy(preset)
        edit["layers"][0]["destination"]["y"] = 0.3
        after = client.post("/api/layouts/preview", json={**preview, "preset": edit}).json()
        assert before["background"] == after["background"]
        assert before["layers"][0]["destination"] != after["layers"][0]["destination"]
        assert client.put(endpoint, json={"revision": 1, "preset": edit}).json()["revision"] == 2
        assert client.put(endpoint, json={"revision": 1, "preset": preset}).status_code == 409
        assert client.post(endpoint + "/archive?revision=2").json()["archived"] is True
        assert client.get("/api/layouts").json() == []
        assert client.get("/api/layouts?include_archived=true").json()[0]["revision"] == 3
        old = client.get(endpoint + "/revisions/1").json()
        assert old["preset"]["layers"][0]["destination"]["y"] == 0.2
        invalid = copy.deepcopy(preset)
        invalid["layers"][0]["source"]["width"] = 1
        assert client.post("/api/layouts", json=invalid).status_code == 422
