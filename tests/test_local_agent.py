import logging
import sqlite3
from pathlib import Path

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


def test_authenticated_tools_expose_full_application_control(config, monkeypatch, tmp_path):
    pytest.importorskip("mcp")
    desktop = "desktop-test-key"
    agent = "a" * 48
    monkeypatch.setenv("PRECUTTOOL_AUTH_TOKEN", desktop)
    monkeypatch.setenv("PRECUTTOOL_MCP_TOKEN", agent)
    monkeypatch.setenv("PRECUTTOOL_MCP_PERMISSIONS", "this-legacy-scope-is-ignored")
    config["paths"]["export_json"] = str(tmp_path / "export.json")
    jpg = tmp_path / "frame.jpg"
    jpg.write_bytes(b"\xff\xd8fake\xff\xd9")
    monkeypatch.setattr("bf_highlight.review.app.source_thumbnail", lambda *args: jpg)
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

        expected = {
            "get_capabilities", "list_projects", "list_sources", "list_clips",
            "get_detection_queue_status", "list_source_events", "list_layout_presets",
            "read_layout_revision", "read_assembly", "trim_clip", "queue_detection",
            "cancel_detection", "preview_source_frame", "create_layout_preset",
            "update_layout_preset", "save_assembly", "set_clip_review_flag",
            "get_processing_diagnostics", "move_project_sources", "relink_source",
            "list_app_operations", "run_app_operation", "call_application_api",
            "get_processing_profile", "update_processing_profile", "list_database_files",
            "query_database", "execute_database_sql", "execute_database_batch", "restore_database_backup",
            "clear_temporary_cache", "reveal_library_item", "restart_application",
            "list_application_logs", "read_application_log",
        }
        assert {tool["name"] for tool in rpc("tools/list")["tools"]} == expected
        capabilities = rpc("tools/call", {"name": "get_capabilities", "arguments": {}})
        assert capabilities["structuredContent"]["permissions"] == ["app:full_control"]

        project = rpc("tools/call", {"name": "list_projects", "arguments": {}})["structuredContent"]["items"][0]
        assert project["id"] == 1 and project["clip_count"] == 2
        sources = rpc("tools/call", {"name": "list_sources", "arguments": {"project_id": 1}})["structuredContent"]["items"]
        assert len(sources) == 1 and sources[0]["id"] == video_id
        assert sources[0]["clip_count"] == 2 and sources[0]["path"].endswith("clip.mp4")
        args = {"project_id": 1, "limit": 1}
        page = rpc("tools/call", {"name": "list_clips", "arguments": args})["structuredContent"]
        assert page["items"][0]["id"] == first and page["next_after_id"] == first
        args["after_id"] = page["next_after_id"]
        page = rpc("tools/call", {"name": "list_clips", "arguments": args})["structuredContent"]
        assert page["items"][0]["category"] == "Second cut" and page["next_after_id"] is None

        events = rpc("tools/call", {"name": "list_source_events", "arguments": {"video_id": video_id}})
        assert events["structuredContent"]["items"] == []
        edit = {"project_id": 1, "clip_id": first, "bounds": {
            "start": 2, "end": 5, "expected_start": 2, "expected_end": 4,
        }}
        result = rpc("tools/call", {"name": "trim_clip", "arguments": edit})
        assert result["structuredContent"] == {"id": first, "start": 2.0, "end": 5.0}
        assert rpc("tools/call", {"name": "trim_clip", "arguments": edit})["isError"]
        image = rpc("tools/call", {"name": "preview_source_frame", "arguments": {
            "video_id": video_id, "time_seconds": 2,
        }})
        assert image["content"][0]["mimeType"] == "image/jpeg"
        profile = rpc("tools/call", {"name": "get_processing_profile", "arguments": {"video_id": video_id}})
        assert not profile.get("isError"), profile
        assert profile["structuredContent"]["verified_options"] == []
        assert rpc("tools/call", {"name": "update_processing_profile", "arguments": {
            "video_id": video_id, "expected_revision": 0, "options": {"threads": 10},
        }})["isError"]

        commands = rpc("tools/call", {"name": "list_app_operations", "arguments": {}})
        assert "create_project" in commands["structuredContent"]

        def operation(name, **kwargs):
            return rpc("tools/call", {"name": "run_app_operation", "arguments": {"operation": name, **kwargs}})

        created = operation("create_project")
        assert not created.get("isError"), created
        target_id = created["structuredContent"]["result"]["id"]
        moved = rpc("tools/call", {"name": "move_project_sources", "arguments": {
            "target_project_id": target_id,
            "move": {"sources": [{"video_id": video_id, "expected_project_id": 1}]},
        }})
        assert not moved.get("isError"), moved
        assert moved["structuredContent"]["items"][0]["id"] == video_id
        moved_clips = rpc("tools/call", {"name": "list_clips", "arguments": {"project_id": target_id}})
        assert moved_clips["structuredContent"]["items"][0]["id"] == first
        empty = operation("create_project")
        empty_id = empty["structuredContent"]["result"]["id"]
        deleted = operation("delete_empty_project", project_id=empty_id)
        assert not deleted.get("isError"), deleted
        assert operation("/api/settings")["isError"]

        api_result = rpc("tools/call", {"name": "call_application_api", "arguments": {
            "method": "GET", "path": "/api/projects",
        }})
        assert not api_result.get("isError"), api_result
        assert api_result["structuredContent"]["result"][0]["id"] == 1
        assert rpc("tools/call", {"name": "call_application_api", "arguments": {
            "method": "GET", "path": "/etc/passwd",
        }})["isError"]
        assert rpc("tools/call", {"name": "call_application_api", "arguments": {
            "method": "GET", "path": "/api/not-a-route",
        }})["isError"]

        moved = rpc("tools/call", {"name": "move_project_sources", "arguments": {
            "target_project_id": 1,
            "move": {"sources": []},
        }})
        assert moved["isError"]

        files = rpc("tools/call", {"name": "list_database_files", "arguments": {}})
        assert files["structuredContent"]["items"][0]["active"]
        query = rpc("tools/call", {"name": "query_database", "arguments": {
            "sql": "SELECT COUNT(*) AS clips FROM highlights",
        }})
        assert query["structuredContent"]["rows"][0]["clips"] == 2
        changed = rpc("tools/call", {"name": "execute_database_sql", "arguments": {
            "sql": "UPDATE highlights SET notes=? WHERE id=?", "parameters": ["edited by MCP", first],
        }})
        assert Path(changed["structuredContent"]["backup_path"]).is_file()

        external_database = Path(config["_root"]) / "external.sqlite"
        with sqlite3.connect(external_database) as external:
            external.execute("CREATE TABLE notes (value TEXT)")
        batch = rpc("tools/call", {"name": "execute_database_batch", "arguments": {
            "database_path": str(external_database),
            "statements": [
                {"sql": "INSERT INTO notes VALUES (?)", "parameters": ["one"]},
                {"sql": "INSERT INTO notes VALUES (?)", "parameters": ["two"]},
            ],
        }})
        assert Path(batch["structuredContent"]["backup_path"]).is_file()
        assert len(batch["structuredContent"]["statements"]) == 2
        external_query = rpc("tools/call", {"name": "query_database", "arguments": {
            "database_path": str(external_database),
            "sql": "SELECT value FROM notes ORDER BY value",
        }})
        assert [row["value"] for row in external_query["structuredContent"]["rows"]] == ["one", "two"]
        assert rpc("tools/call", {"name": "list_application_logs", "arguments": {}})["structuredContent"]["items"][0]["name"] == "activity"
        diagnostics = rpc("tools/call", {"name": "get_processing_diagnostics", "arguments": {}})
        assert diagnostics["structuredContent"]["database"]["integrity"] == "ok"





def test_move_sources_retains_ids_metadata_and_order(tmp_path):
    from bf_highlight.review.project_sources import ProjectSourceMove, move_sources

    db = connect(tmp_path / "move.sqlite")
    try:
        db.execute("INSERT INTO projects(id,name) VALUES(2,'Blockfront')")
        db.commit()
        source_ids = []
        clip_ids = []
        for n, timestamp in enumerate(("2026-12-04T10:00:00Z", "2026-12-03T10:00:00Z")):
            source_id = upsert_video(db, {
                "project_id": 1, "path": str(tmp_path / f"clip{n}.mp4"), "sha256": str(n),
                "size_bytes": 1, "duration": 30, "fps": 60, "width": 640, "height": 360,
                "video_codec": "h264", "audio_codec": "", "audio_channels": 0,
                "recording_time_utc": timestamp, "recording_time_source": "filename",
            })
            source_ids.append(source_id)
            clip_id = add_highlight(db, source_id, 2, 4)
            clip_ids.append(clip_id)
            db.execute("UPDATE highlights SET tags='flank', notes='keep' WHERE id=?", (clip_id,))
            db.execute("INSERT INTO events(video_id,timestamp,event_type,confidence,signals_json) VALUES(?,3,'kill',1,'{}')", (source_id,))
        db.commit()
        request = ProjectSourceMove(sources=[
            {"video_id": source_id, "expected_project_id": 1} for source_id in source_ids
        ])
        result = move_sources(db, 2, request)
        assert [row["id"] for row in result["items"]] == source_ids[::-1]
        assert [row["project_id"] for row in result["items"]] == [2, 2]
        assert [row["video_id"] for row in db.execute("SELECT video_id FROM events ORDER BY id")] == source_ids
        assert [(row["id"], row["tags"], row["notes"]) for row in db.execute(
            "SELECT id,tags,notes FROM highlights ORDER BY id"
        )] == [(clip_id, "flank", "keep") for clip_id in clip_ids]
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as conflict:
            move_sources(db, 2, request)
        assert conflict.value.status_code == 409
        assert db.execute("SELECT COUNT(*) FROM videos WHERE project_id=2").fetchone()[0] == 2
    finally:
        db.close()
