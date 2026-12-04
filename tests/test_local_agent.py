import logging

import pytest
from fastapi.testclient import TestClient

from bf_highlight.db import add_highlight, connect, upsert_video
from bf_highlight.review.app import create_app
from bf_highlight.review.local_agent import MCP_PATH


@pytest.fixture
def config(tmp_path):
    database = tmp_path / "state.sqlite"
    yield {"_root": str(tmp_path), "paths": {"database": str(database)}, "review": {"host": "127.0.0.1"}}
    logger = logging.getLogger(f"bf-highlight-detection-{database}")
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()


def test_missing_token_keeps_endpoint_disabled(config, monkeypatch):
    monkeypatch.delenv("PRECUTTOOL_MCP_TOKEN", raising=False)
    monkeypatch.delenv("PRECUTTOOL_AUTH_TOKEN", raising=False)
    with TestClient(create_app(config)) as client:
        assert client.post(MCP_PATH).status_code == 404


def test_agent_transport_is_loopback_only(config, monkeypatch):
    monkeypatch.setenv("PRECUTTOOL_MCP_TOKEN", "a" * 48)
    monkeypatch.setenv("PRECUTTOOL_AUTH_TOKEN", "desktop-test-key")
    config["review"]["host"] = "0.0.0.0"
    with pytest.raises(ValueError, match="loopback"):
        create_app(config)


def test_authenticated_tools_read_existing_project_and_clip(config, monkeypatch, tmp_path):
    pytest.importorskip("mcp")
    desktop = "desktop-test-key"
    agent = "a" * 48
    monkeypatch.setenv("PRECUTTOOL_AUTH_TOKEN", desktop)
    monkeypatch.setenv("PRECUTTOOL_MCP_TOKEN", agent)
    with TestClient(create_app(config), base_url="http://127.0.0.1:8765") as client:
        db = connect(tmp_path / "state.sqlite")
        try:
            video_id = upsert_video(db, {
                "project_id": 1, "path": str(tmp_path / "clip.mp4"), "sha256": "fixture",
                "size_bytes": 1, "duration": 30, "fps": 60, "width": 640, "height": 360,
                "video_codec": "h264", "audio_codec": "", "audio_channels": 0,
            })
            first = add_highlight(db, video_id, 2, 4, category="First cut")
            add_highlight(db, video_id, 8, 12, category="Second cut")
        finally:
            db.close()
        headers = {"Authorization": f"Bearer {agent}", "Accept": "application/json, text/event-stream"}
        init = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"},
        }}
        assert client.post(MCP_PATH, json=init).status_code == 401
        assert client.post(MCP_PATH, json=init, headers={**headers, "Authorization": f"Bearer {desktop}"}).status_code == 401
        assert client.post(MCP_PATH, json=init, headers={**headers, "Origin": "https://example.invalid"}).status_code == 403
        assert client.get("/api/projects", headers=headers).status_code == 401
        assert client.get("/api/projects", headers={"Authorization": f"Bearer {desktop}"}).status_code == 200
        response = client.post(MCP_PATH, json=init, headers=headers)
        assert response.status_code == 200, response.text
        headers["MCP-Protocol-Version"] = response.json()["result"]["protocolVersion"]

        def rpc(method, params=None):
            body = {"jsonrpc": "2.0", "id": 2, "method": method}
            if params is not None:
                body["params"] = params
            result = client.post(MCP_PATH, json=body, headers=headers)
            assert result.status_code == 200, result.text
            return result.json()["result"]

        assert {tool["name"] for tool in rpc("tools/list")["tools"]} == {
            "get_capabilities", "list_projects", "list_sources", "list_clips", "get_detection_queue_status",
            "list_source_events",
        }
        result = rpc("tools/call", {"name": "list_projects", "arguments": {}})
        assert "structuredContent" in result, result
        project = result["structuredContent"]["items"][0]
        assert project["id"] == 1 and project["clip_count"] == 2
        assert "input_dir" not in project and "settings" not in project
        sources = rpc("tools/call", {"name": "list_sources", "arguments": {"project_id": 1}})["structuredContent"]["items"]
        assert len(sources) == 1 and sources[0]["id"] == video_id
        assert sources[0]["clip_count"] == 2 and "source" not in sources[0]
        args = {"project_id": 1, "limit": 1}
        page = rpc("tools/call", {"name": "list_clips", "arguments": args})["structuredContent"]
        assert page["items"][0]["id"] == first and page["next_after_id"] == first
        args["after_id"] = page["next_after_id"]
        page = rpc("tools/call", {"name": "list_clips", "arguments": args})["structuredContent"]
        assert page["items"][0]["category"] == "Second cut" and page["next_after_id"] is None
