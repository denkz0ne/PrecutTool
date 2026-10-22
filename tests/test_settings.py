import tempfile
import unittest
import logging
import os
import threading
import json
import zipfile
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient

from bf_highlight.db import connect, get_app_settings, save_app_settings
from bf_highlight.review.app import create_app
import bf_highlight.review.app as review_app


class SettingsTests(unittest.TestCase):
    def test_virtualizer_asset_is_served_with_review_app(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"_root": str(root), "paths": {"database": str(root / "state.sqlite"), "export_json": str(root / "export.json")}}
            logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
            try:
                with patch.dict(os.environ, {"PRECUTTOOL_AUTH_TOKEN": "test-only-token"}):
                    with TestClient(create_app(config)) as client:
                        response = client.get("/static/list_virtualizer.js", headers={"Authorization": "Bearer test-only-token"})
                        self.assertEqual(200, response.status_code)
                        self.assertIn("visibleRange", response.text)
            finally:
                for handler in list(logger.handlers):
                    if getattr(handler, "baseFilename", None) == str(root / "logs" / "detection.log"):
                        logger.removeHandler(handler)
                        handler.close()

    def test_settings_defaults_and_values_survive_database_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.sqlite"
            db = connect(path)
            try:
                self.assertTrue(get_app_settings(db)["auto_detect_on_scan"])
                saved = save_app_settings(db, {"auto_detect_on_scan": False, "preview_volume": 0.4, "clip_name_pattern": "{map} {event_tags}", "blockfront_player_uuid": "player-uuid", "blockfront_api_base_url": "https://stats.example.test/v1", "blockfront_api_key": " test-secret ", "slow_motion_high_fps": True})
                self.assertFalse(saved["auto_detect_on_scan"])
                self.assertEqual(0.4, saved["preview_volume"])
            finally:
                db.close()
            db = connect(path)
            try:
                values = get_app_settings(db)
                self.assertFalse(values["auto_detect_on_scan"])
                self.assertEqual(0.4, values["preview_volume"])
                self.assertEqual(2.0, values["final_render_stability_seconds"])
                self.assertEqual("{map} {event_tags}", values["clip_name_pattern"])
                self.assertEqual("player-uuid", values["blockfront_player_uuid"])
                self.assertEqual("https://stats.example.test/v1/", values["blockfront_api_base_url"])
                self.assertEqual("test-secret", values["blockfront_api_key"])
                self.assertTrue(values["slow_motion_high_fps"])
            finally:
                db.close()

    def test_rejects_unknown_or_out_of_range_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = connect(Path(tmp) / "settings.sqlite")
            try:
                for values in ({"auto_detect_on_scan": "false"}, {"slow_motion_high_fps": "true"}, {"clip_name_pattern": "{not_a_field}"}, {"preview_volume": 3}, {"final_render_max_depth": 1.5}, {"last_active_project_id": 0}, {"last_active_project_id": 1.5}, {"blockfront_api_base_url": "https://user:pass@example.test/v1"}, {"blockfront_api_key": 123}, {"arbitrary_key": 1}):
                    with self.subTest(values=values), self.assertRaises(ValueError):
                        save_app_settings(db, values)
            finally:
                db.close()

    def test_last_active_project_setting_survives_database_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.sqlite"
            db = connect(path)
            try:
                self.assertEqual(1, get_app_settings(db)["last_active_project_id"])
                saved = save_app_settings(db, {"last_active_project_id": 2})
                self.assertEqual(2, saved["last_active_project_id"])
            finally:
                db.close()
            db = connect(path)
            try:
                self.assertEqual(2, get_app_settings(db)["last_active_project_id"])
            finally:
                db.close()

    def test_desktop_token_protects_local_api_and_sets_security_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"_root": str(root), "paths": {"database": str(root / "state.sqlite"), "export_json": str(root / "export.json")}}
            logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
            try:
                with patch.dict(os.environ, {"PRECUTTOOL_AUTH_TOKEN": "test-only-token"}):
                    with TestClient(create_app(config)) as client:
                        self.assertEqual(401, client.get("/api/settings").status_code)
                        response = client.get("/api/settings", headers={"Authorization": "Bearer test-only-token"})
                        self.assertEqual(200, response.status_code)
                        self.assertIn("Content-Security-Policy", response.headers)
            finally:
                for handler in list(logger.handlers):
                    if getattr(handler, "baseFilename", None) == str(root / "logs" / "detection.log"):
                        logger.removeHandler(handler)
                        handler.close()

    def test_project_activation_is_validated_and_persists_across_app_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"_root": str(root), "paths": {"database": str(root / "state.sqlite"), "export_json": str(root / "export.json")}}
            logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
            headers = {"Authorization": "Bearer test-only-token"}
            try:
                with patch.dict(os.environ, {"PRECUTTOOL_AUTH_TOKEN": "test-only-token"}):
                    with TestClient(create_app(config)) as client:
                        created = client.post("/api/projects", headers=headers)
                        self.assertEqual(200, created.status_code)
                        project_id = created.json()["id"]
                        activated = client.post(f"/api/projects/{project_id}/activate", headers=headers)
                        self.assertEqual(200, activated.status_code)
                        self.assertEqual(project_id, client.get("/api/settings", headers=headers).json()["last_active_project_id"])
                        self.assertEqual(404, client.post("/api/projects/99999/activate", headers=headers).status_code)
                    with TestClient(create_app(config)) as client:
                        self.assertEqual(project_id, client.get("/api/settings", headers=headers).json()["last_active_project_id"])
            finally:
                for handler in list(logger.handlers):
                    if getattr(handler, "baseFilename", None) == str(root / "logs" / "detection.log"):
                        logger.removeHandler(handler)
                        handler.close()

    def test_review_api_closes_database_connections_on_success_and_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"_root": str(root), "paths": {"database": str(root / "state.sqlite"), "export_json": str(root / "export.json")}}
            logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
            connections = []

            class TrackedConnection:
                def __init__(self, path):
                    self.connection = connect(path)
                    self.closed = False

                def __getattr__(self, name):
                    return getattr(self.connection, name)

                def close(self):
                    self.closed = True
                    self.connection.close()

            def tracked_connect(path):
                tracked = TrackedConnection(path)
                connections.append(tracked)
                return tracked

            try:
                with patch("bf_highlight.review.app.connect", side_effect=tracked_connect), patch.dict(os.environ, {"PRECUTTOOL_AUTH_TOKEN": "test-only-token"}):
                    with TestClient(create_app(config)) as client:
                        activity = client.get("/api/activity", headers={"Authorization": "Bearer test-only-token"})
                        self.assertEqual(200, activity.status_code)
                        self.assertEqual(200, client.post("/api/activity", headers={"Authorization": "Bearer test-only-token"}, json={"message": "connection cleanup"}).status_code)
                        response = client.post("/api/projects", headers={"Authorization": "Bearer test-only-token"})
                        self.assertEqual(200, response.status_code)
                        project_id = response.json()["id"]
                        self.assertEqual(200, client.post(f"/api/projects/{project_id}/archive", headers={"Authorization": "Bearer test-only-token"}).status_code)
                        self.assertEqual(200, client.delete(f"/api/projects/{project_id}", headers={"Authorization": "Bearer test-only-token"}).status_code)
                        self.assertEqual(404, client.get("/media/99999", headers={"Authorization": "Bearer test-only-token"}).status_code)
                        self.assertEqual(404, client.get("/media/video/99999", headers={"Authorization": "Bearer test-only-token"}).status_code)
                        self.assertEqual(404, client.post("/api/highlights", headers={"Authorization": "Bearer test-only-token"}, json={"source": "missing.mp4", "start": 1, "end": 2}).status_code)
                        self.assertEqual(404, client.delete("/api/highlights/99999", headers={"Authorization": "Bearer test-only-token"}).status_code)
                        self.assertEqual(404, client.post("/api/highlights/99999", headers={"Authorization": "Bearer test-only-token"}, json={"start": 1, "end": 2}).status_code)
                        self.assertEqual(400, client.post("/api/videos/99999/review", headers={"Authorization": "Bearer test-only-token"}, json={"review_status": "done"}).status_code)
                self.assertTrue(all(connection.closed for connection in connections))
            finally:
                for connection in connections:
                    if not connection.closed:
                        connection.close()
                for handler in list(logger.handlers):
                    logger.removeHandler(handler)
                    handler.close()

    def test_diagnostics_bundle_is_redacted_and_contains_database_health(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"_root": str(root), "paths": {"database": str(root / "private-profile" / "state.sqlite"), "export_json": str(root / "export.json")}}
            logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
            try:
                with patch.dict(os.environ, {"PRECUTTOOL_AUTH_TOKEN": "test-only-token", "PRECUTTOOL_VERSION": "0.3.0"}):
                    with TestClient(create_app(config)) as client:
                        response = client.post("/api/system/diagnostics-bundle", headers={"Authorization": "Bearer test-only-token"})
                        self.assertEqual(200, response.status_code)
                        with zipfile.ZipFile(BytesIO(response.content)) as bundle:
                            payload = json.loads(bundle.read("diagnostics.json"))
                            self.assertIn("README.txt", bundle.namelist())
                        self.assertEqual("0.3.0", payload["version"])
                        self.assertEqual("ok", payload["database_integrity"])
                        self.assertNotIn(str(root), response.content.decode("utf-8", errors="ignore"))
            finally:
                for handler in list(logger.handlers):
                    if getattr(handler, "baseFilename", None) == str(root / "logs" / "detection.log"):
                        logger.removeHandler(handler)
                        handler.close()

    def test_diagnostics_reports_desktop_package_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"_root": str(root), "paths": {"database": str(root / "state.sqlite"), "export_json": str(root / "export.json")}}
            logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
            try:
                with patch.dict(os.environ, {"PRECUTTOOL_AUTH_TOKEN": "test-only-token", "PRECUTTOOL_VERSION": "0.2.0"}):
                    with TestClient(create_app(config)) as client:
                        response = client.get("/api/diagnostics", headers={"Authorization": "Bearer test-only-token"})
                        self.assertEqual(200, response.status_code)
                        self.assertEqual("0.2.0", response.json()["version"])
            finally:
                for handler in list(logger.handlers):
                    if getattr(handler, "baseFilename", None) == str(root / "logs" / "detection.log"):
                        logger.removeHandler(handler)
                        handler.close()

    def test_restore_preflight_requires_desktop_auth_and_reports_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"_root": str(root), "paths": {"database": str(root / "state.sqlite"), "export_json": str(root / "export.json")}}
            logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
            try:
                with patch.dict(os.environ, {"PRECUTTOOL_AUTH_TOKEN": "test-only-token"}):
                    with TestClient(create_app(config)) as client:
                        self.assertEqual(401, client.get("/api/system/restore-preflight").status_code)
                        response = client.get(
                            "/api/system/restore-preflight",
                            headers={"Authorization": "Bearer test-only-token"},
                        )
                        self.assertEqual(200, response.status_code)
                        self.assertEqual({"ready": True, "reasons": []}, response.json())
            finally:
                for handler in list(logger.handlers):
                    if getattr(handler, "baseFilename", None) == str(root / "logs" / "detection.log"):
                        logger.removeHandler(handler)
                        handler.close()

    def test_restore_preflight_blocks_detection_and_export_work(self):
        check_busy = getattr(review_app, "_restore_busy_reasons", None)
        self.assertTrue(callable(check_busy), "restore busy-state checker is not implemented")

        reasons = check_busy(
            {"12": {"state": "queued"}, "13": {"state": "failed"}, "14": {"state": "detecting"}},
            active_exports=1,
        )

        self.assertEqual(2, len(reasons))
        self.assertTrue(any("detection" in reason.lower() for reason in reasons))
        self.assertTrue(any("export" in reason.lower() for reason in reasons))

    def test_shutdown_for_restore_signals_only_after_ready_preflight(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"_root": str(root), "paths": {"database": str(root / "state.sqlite"), "export_json": str(root / "export.json")}}
            shutdown_requested = threading.Event()
            logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
            try:
                with patch.dict(os.environ, {"PRECUTTOOL_AUTH_TOKEN": "test-only-token"}):
                    app = create_app(config)
                    app.state.shutdown_callback = shutdown_requested.set
                    with TestClient(app) as client:
                        response = client.post(
                            "/api/system/shutdown-for-restore",
                            headers={"Authorization": "Bearer test-only-token"},
                        )
                        self.assertEqual(200, response.status_code)
                        self.assertEqual({"shutting_down": True}, response.json())
                        self.assertTrue(shutdown_requested.is_set())
            finally:
                for handler in list(logger.handlers):
                    if getattr(handler, "baseFilename", None) == str(root / "logs" / "detection.log"):
                        logger.removeHandler(handler)
                        handler.close()

    def test_third_party_notices_download_includes_packaged_component_licenses(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            resources = root / "resources"
            expected = {
                resources / "server" / "_internal" / "fastapi-1.dist-info" / "licenses" / "LICENSE": "FastAPI MIT license fixture",
                resources / "server" / "_internal" / "onnxruntime" / "ThirdPartyNotices.txt": "ONNX Runtime notice fixture",
                resources / "ffmpeg" / "LICENSE.txt": "FFmpeg LGPL license fixture",
                resources / "LICENSES.chromium.html": "Electron and Chromium notices fixture",
                resources / "licenses" / "yaml" / "yaml-LICENSE.txt": "yaml ISC license fixture",
                root / "LICENSE.electron.txt": "Electron MIT license fixture",
                root / "LICENSES.chromium.html": "Chromium notices fixture",
            }
            for path, body in expected.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(body, encoding="utf-8")
            config = {"_root": str(root), "paths": {"database": str(root / "state.sqlite"), "export_json": str(root / "export.json")}}
            logger = logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
            headers = {"Authorization": "Bearer test-only-token"}
            try:
                with patch.dict(os.environ, {"PRECUTTOOL_AUTH_TOKEN": "test-only-token", "PRECUTTOOL_LICENSE_ROOT": str(resources), "PRECUTTOOL_EXECUTABLE_ROOT": str(root)}):
                    with TestClient(create_app(config)) as client:
                        response = client.get("/api/system/third-party-notices", headers=headers)
                        self.assertEqual(200, response.status_code)
                        self.assertEqual("application/zip", response.headers["content-type"])
                        with zipfile.ZipFile(BytesIO(response.content)) as archive:
                            names = set(archive.namelist())
                            self.assertIn("python/fastapi-1.dist-info/licenses/LICENSE", names)
                            self.assertIn("python/onnxruntime/ThirdPartyNotices.txt", names)
                            self.assertIn("ffmpeg/LICENSE.txt", names)
                            self.assertIn("electron/LICENSE.electron.txt", names)
                            self.assertIn("electron/LICENSES.chromium.html", names)
                            self.assertIn("node/yaml/yaml-LICENSE.txt", names)
                            self.assertIn(b"FFmpeg LGPL license fixture", archive.read("ffmpeg/LICENSE.txt"))
                        self.assertEqual(401, client.get("/api/system/third-party-notices").status_code)
            finally:
                for handler in list(logger.handlers):
                    if getattr(handler, "baseFilename", None) == str(root / "logs" / "detection.log"):
                        logger.removeHandler(handler)
                        handler.close()


if __name__ == "__main__":
    unittest.main()
