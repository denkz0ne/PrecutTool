"""Authenticated MCP dispatch into PrecutTool application handlers."""

from string import Formatter
from urllib.parse import quote, unquote
import hashlib
import os
from pathlib import Path
import secrets

# Stable named tools sit beside an internal API bridge that reuses the same app services.
OPERATIONS = {
    "project_details": ("GET", "/api/projects"),
    "app_settings": ("GET", "/api/settings"),
    "save_app_settings": ("POST", "/api/settings"),
    "activity": ("GET", "/api/activity"),
    "desktop_view_state": ("GET", "/api/ui-context"),
    "save_desktop_view_state": ("POST", "/api/ui-context"),
    "create_project": ("POST", "/api/projects"),
    "update_project": ("POST", "/api/projects/{project_id}"),
    "activate_project": ("POST", "/api/projects/{project_id}/activate"),
    "archive_project": ("POST", "/api/projects/{project_id}/archive"),
    "delete_empty_project": ("DELETE", "/api/projects/{project_id}"),
    "scan_project": ("POST", "/api/projects/{project_id}/scan"),
    "project_statistics": ("GET", "/api/projects/{project_id}/statistics"),
    "list_final_renders": ("GET", "/api/projects/{project_id}/final-renders"),
    "scan_final_renders": ("POST", "/api/projects/{project_id}/final-renders/refresh"),
    "set_final_render_state": ("POST", "/api/final-renders/{record_id}/state"),
    "match_status": ("GET", "/api/matches/status"),
    "list_matches": ("GET", "/api/matches"),
    "sync_matches": ("POST", "/api/matches/sync"),
    "set_video_match": ("POST", "/api/videos/{record_id}/match"),
    "set_video_review": ("POST", "/api/videos/{record_id}/review"),
    "create_clip": ("POST", "/api/highlights"),
    "edit_clip": ("POST", "/api/highlights/{record_id}"),
    "duplicate_clip": ("POST", "/api/highlights/{record_id}/duplicate"),
    "delete_clip": ("DELETE", "/api/highlights/{record_id}"),
    "recycle_video": ("DELETE", "/api/videos/{record_id}"),
    "create_clip_from_event": ("POST", "/api/videos/{record_id}/event-clip"),
    "apply_clip_naming": ("POST", "/api/highlights/{record_id}/apply-name"),
    "detection_jobs": ("GET", "/api/detections"),
    "pause_detection": ("POST", "/api/detections/pause"),
    "resume_detection": ("POST", "/api/detections/resume"),
    "read_detection_proposal": ("GET", "/api/videos/{record_id}/detection-proposal"),
    "apply_detection_proposal": ("POST", "/api/videos/{record_id}/detection-proposals/{proposal_id}/apply"),
    "preview_layout_geometry": ("POST", "/api/layouts/preview"),
    "archive_layout": ("POST", "/api/layouts/{preset_id}/archive"),
    "workflow_preferences": ("GET", "/api/workflow-preferences"),
    "save_workflow_preferences": ("POST", "/api/workflow-preferences"),
    "save_export_preset": ("POST", "/api/export-presets"),
    "delete_export_preset": ("DELETE", "/api/export-presets/{preset_name}"),
    "navigation_preferences": ("GET", "/api/navigation-preferences"),
    "save_navigation_preferences": ("POST", "/api/navigation-preferences"),
    "export_history": ("GET", "/api/projects/{project_id}/export/history"),
    "check_assembly": ("POST", "/api/projects/{project_id}/assembly/preflight"),
    "export_assembly": ("POST", "/api/projects/{project_id}/assembly/export"),
    "check_vegas_export": ("POST", "/api/projects/{project_id}/export/preflight"),
    "cancel_vegas_preflight": ("DELETE", "/api/projects/{project_id}/export/preflight/{preflight_token}"),
    "export_to_vegas": ("POST", "/api/projects/{project_id}/export/vegas"),
    "database_backup": ("POST", "/api/system/database-backup"),
    "database_restore_preflight": ("GET", "/api/system/restore-preflight"),
    "third_party_notices": ("GET", "/api/system/third-party-notices"),
    "library_item_path": ("GET", "/api/desktop/items/{kind}/{record_id}/path"),
}

CONFIRM_OPERATIONS = {
    "delete_empty_project", "delete_clip", "recycle_video",
    "archive_project", "delete_export_preset", "archive_layout",
}


def operation_catalog():
    return {
        name: {
            "method": method,
            "arguments": [field for _, field, _, _ in Formatter().parse(path) if field],
        }
        for name, (method, path) in OPERATIONS.items()
    }


def _command_path(template, arguments):
    fields = {field for _, field, _, _ in Formatter().parse(template) if field}
    if not fields.issubset(arguments):
        raise ValueError(f"Missing operation arguments: {', '.join(sorted(fields - arguments.keys()))}")
    values = {}
    for key in fields:
        value = arguments[key]
        if key == "preset_name":
            segments = value.split("/")
            if any(not segment or segment in (".", "..") for segment in segments) or "\\" in value:
                raise ValueError("Invalid preset name path.")
        values[key] = quote(str(value), safe="")
    return template.format_map(values)


def _validate_api_request(app, method, path, query, payload):
    if method not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
        raise ValueError("Unsupported application API method.")
    if not isinstance(path, str) or not path.startswith("/api/") or path.startswith("//"):
        raise ValueError("Only PrecutTool's internal /api routes are available.")
    if len(path) > 2048 or any(character in path for character in ("\\", "?", "#")):
        raise ValueError("Invalid application API path.")
    if any(ord(character) < 32 for character in path):
        raise ValueError("Invalid application API path.")
    if any(segment in {".", ".."} for segment in unquote(path).split("/")):
        raise ValueError("Invalid application API path.")
    if path in {"/api/system/shutdown-for-restore", "/api/system/browse-folder", "/api/system/browse-video"}:
        raise ValueError("Use the matching managed host operation for this desktop-only action.")
    if not isinstance(query, (dict, type(None))) or not isinstance(payload, (dict, type(None))):
        raise ValueError("Query parameters and request payload must be JSON objects.")
    matched = any(
        method in getattr(route, "methods", set())
        and getattr(route, "path", "").startswith("/api/")
        and route.path_regex.fullmatch(path)
        for route in app.routes
        if hasattr(route, "path_regex")
    )
    if not matched:
        raise ValueError("No PrecutTool API route matches this method and path.")


def _write_artifact(data, output_path, overwrite):
    destination = Path(output_path).expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{secrets.token_hex(8)}.tmp")
    try:
        with temporary.open("xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if overwrite:
            os.replace(temporary, destination)
        else:
            os.link(temporary, destination)
    except FileExistsError as error:
        raise ValueError("Output file already exists. Set overwrite=true to replace it.") from error
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
    return {
        "path": str(destination),
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def app_operation_dispatcher(app, desktop_token):
    from httpx import ASGITransport, AsyncClient

    async def request(method, path, query=None, payload=None, output_path=None, overwrite=False):
        _validate_api_request(app, method, path, query, payload)
        if method == "GET" and payload is not None:
            raise ValueError("GET operations do not accept a payload.")
        async with AsyncClient(
            transport=ASGITransport(app=app, client=("127.0.0.1", 0)),
            base_url="http://127.0.0.1",
            headers={"Authorization": f"Bearer {desktop_token}"},
        ) as client:
            response = await client.request(method, path, params=query, json=payload)
        if response.is_error:
            try:
                detail = response.json().get("detail")
            except (ValueError, AttributeError):
                detail = response.text[:1000]
            raise ValueError(f"PrecutTool API failed (HTTP {response.status_code}): {detail or 'request failed'}")

        content_type = response.headers.get("content-type", "").split(";", 1)[0].lower()
        body = response.content
        if "json" in content_type or content_type.endswith("+json"):
            return response.json()
        if content_type.startswith("text/"):
            return {"media_type": content_type, "text": body.decode("utf-8", errors="replace")}
        if output_path:
            return {"media_type": content_type or "application/octet-stream", **_write_artifact(body, output_path, overwrite)}
        if len(body) <= 262144:
            import base64
            return {
                "media_type": content_type or "application/octet-stream",
                "size_bytes": len(body),
                "sha256": hashlib.sha256(body).hexdigest(),
                "base64": base64.b64encode(body).decode("ascii"),
            }
        raise ValueError("Binary response exceeds the inline limit. Supply output_path to save it locally.")

    async def dispatch(operation, arguments, query, payload, output_path=None, overwrite=False):
        if operation not in OPERATIONS:
            raise ValueError("Unknown PrecutTool operation.")
        method, template = OPERATIONS[operation]
        path = _command_path(template, arguments)
        result = await request(method, path, query, payload, output_path, overwrite)
        return {"result": result}

    return {"dispatch": dispatch, "request": request}
