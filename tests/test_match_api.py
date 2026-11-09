import os
import logging
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from bf_highlight.db import connect, upsert_video
from bf_highlight.review.app import create_app


class TestMatchApi:
    def test_manual_sync_archives_matches_and_failure_keeps_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"_root": str(root), "paths": {"database": str(root / "state.sqlite"), "export_json": str(root / "export.json")}}
            logger = logging.getLogger(f"bf-highlight-detection-{root / 'state.sqlite'}")
            try:
                with patch.dict(os.environ, {"PRECUTTOOL_AUTH_TOKEN": "test-only-token"}), patch("bf_highlight.review.app.fetch_vuis_matches", return_value=[{"match_id":"m1", "map":"Ardennes", "game":"Frontlines", "ended_at":"2026-10-10T12:10:00Z", "duration_seconds":600, "result":"win"}]) as fetch:
                    with TestClient(create_app(config)) as client:
                        settings = client.get("/api/settings", headers={"Authorization":"Bearer test-only-token"}).json()
                        settings["blockfront_match_source_url"] = "https://vuis.dev/bfstats/players/Fixture/matches"
                        settings["blockfront_api_key"] = "private-test-key"
                        saved = client.post("/api/settings", headers={"Authorization":"Bearer test-only-token"}, json={"settings":settings})
                        saved.raise_for_status()
                        assert saved.json()["blockfront_api_key"] == ""
                        assert saved.json()["blockfront_api_key_configured"] is True
                        assert "private-test-key" not in saved.text
                        response = client.post("/api/matches/sync", headers={"Authorization":"Bearer test-only-token"})
                        assert response.status_code == 200
                        assert response.json()["fetched"] == 1
                        assert fetch.call_args.args[:2] == ("https://vuis.dev/bfstats/players/Fixture/matches", {})
                        assert not fetch.call_args.kwargs
                        client.post("/api/settings", headers={"Authorization":"Bearer test-only-token"}, json={"settings":{"preview_volume":0.8}}).raise_for_status()
                        public_settings = client.get("/api/settings", headers={"Authorization":"Bearer test-only-token"}).json()
                        assert public_settings["blockfront_api_key"] == ""
                        assert public_settings["blockfront_api_key_configured"] is True
                        assert client.get("/api/matches", headers={"Authorization":"Bearer test-only-token"}).json()[0]["match_id"] == "m1"
                        client.post("/api/settings", headers={"Authorization":"Bearer test-only-token"}, json={"settings":{"blockfront_match_enabled":False}}).raise_for_status()
                        assert client.get("/api/matches", headers={"Authorization":"Bearer test-only-token"}).json() == []
                        assert client.post("/api/matches/sync", headers={"Authorization":"Bearer test-only-token"}).status_code == 409
                        assert fetch.call_count == 1
                        client.post("/api/settings", headers={"Authorization":"Bearer test-only-token"}, json={"settings":{"blockfront_match_enabled":True}}).raise_for_status()
                        fetch.side_effect = RuntimeError("offline")
                        failed = client.post("/api/matches/sync", headers={"Authorization":"Bearer test-only-token"})
                        assert failed.status_code == 502
                        assert "offline" in failed.json()["status"]["error"]
                        assert client.get("/api/matches", headers={"Authorization":"Bearer test-only-token"}).json()[0]["match_id"] == "m1"
                        client.post("/api/settings", headers={"Authorization":"Bearer test-only-token"}, json={"settings":{"blockfront_clear_api_key":True}}).raise_for_status()
                        assert client.get("/api/settings", headers={"Authorization":"Bearer test-only-token"}).json()["blockfront_api_key_configured"] is False
            finally:
                for handler in list(logger.handlers):
                    if getattr(handler, "baseFilename", None) == str(root / "logs" / "detection.log"):
                        logger.removeHandler(handler)
                        handler.close()

    def test_video_match_confirmation_persists_snapshot_and_can_be_cleared(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"_root": str(root), "paths": {"database": str(root / "state.sqlite"), "export_json": str(root / "export.json")}}
            logger = logging.getLogger(f"bf-highlight-detection-{root / 'state.sqlite'}")
            try:
                db = connect(root / "state.sqlite")
                video_id = upsert_video(db, {"path":str(root / "video.mp4"), "sha256":"video", "size_bytes":1, "duration":60, "fps":30, "width":640, "height":360, "video_codec":"h264", "audio_codec":"aac", "audio_channels":2, "recording_time_utc":"2026-10-10T12:00:00Z", "recording_time_source":"metadata"})
                db.execute("INSERT INTO blockfront_matches(match_id, match_json) VALUES('m1', '{\"match_id\":\"m1\",\"map\":\"Ardennes\",\"game\":\"Frontlines\",\"ended_at\":\"2026-10-10T12:10:00Z\",\"duration_seconds\":600}')")
                db.commit(); db.close()
                with patch.dict(os.environ, {"PRECUTTOOL_AUTH_TOKEN":"test-only-token"}), TestClient(create_app(config)) as client:
                    headers = {"Authorization":"Bearer test-only-token"}
                    row = next(v for v in client.get("/api/videos", headers=headers).json() if v["id"] == video_id)
                    assert row["match_candidates"][0]["map"] == "Ardennes"
                    assert client.post(f"/api/videos/{video_id}/match", headers=headers, json={"match_id":"m1"}).status_code == 200
                    assert next(v for v in client.get("/api/videos", headers=headers).json() if v["id"] == video_id)["match_snapshot"]["map"] == "Ardennes"
                    client.post("/api/settings", headers=headers, json={"settings":{"blockfront_match_enabled":False}}).raise_for_status()
                    row = client.get("/api/videos", headers=headers).json()[0]
                    assert (row["match_id"], row["match_snapshot"], row["match_candidates"]) == ("", {}, [])
                    assert client.post(f"/api/videos/{video_id}/match", headers=headers, json={"match_id":None}).status_code == 409
                    client.post("/api/settings", headers=headers, json={"settings":{"blockfront_match_enabled":True}}).raise_for_status()
                    assert client.get("/api/videos", headers=headers).json()[0]["match_id"] == "m1"
                    assert client.post(f"/api/videos/{video_id}/match", headers=headers, json={"match_id":None}).status_code == 200
            finally:
                for handler in list(logger.handlers):
                    if getattr(handler, "baseFilename", None) == str(root / "logs" / "detection.log"):
                        logger.removeHandler(handler)
                        handler.close()
