"""Allowlisted dispatch to application handlers for the MCP management scope."""

from string import Formatter
from urllib.parse import quote

# Desktop file pickers, session shutdown, raw media, and credential management
# are host operations. None of them is a generic HTTP endpoint for this scope.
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
            "confirmation": name in CONFIRM_OPERATIONS,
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
            # The desktop route accepts encoded slashes inside a preset name.
            segments = value.split("/")
            if any(not segment or segment in (".", "..") for segment in segments) or "\\" in value:
                raise ValueError("Invalid preset name path.")
        values[key] = quote(str(value), safe="")
    return template.format_map(values)


def app_operation_dispatcher(app, desktop_token):
    from httpx import ASGITransport, AsyncClient

    async def dispatch(operation, arguments, query, payload, confirm):
        if operation not in OPERATIONS:
            raise ValueError("Unknown PrecutTool operation.")
        if operation in CONFIRM_OPERATIONS and not confirm:
            raise ValueError("This operation requires explicit confirmation.")
        method, template = OPERATIONS[operation]
        if method == "GET" and payload is not None:
            raise ValueError("Read operations do not accept a payload.")
        path = _command_path(template, arguments)
        async with AsyncClient(
            transport=ASGITransport(app=app, client=("127.0.0.1", 0)),
            base_url="http://127.0.0.1",
            headers={"Authorization": f"Bearer {desktop_token}"},
        ) as client:
            response = await client.request(method, path, params=query, json=payload)
        if response.is_error:
            raise ValueError(f"PrecutTool operation failed (HTTP {response.status_code}).")
        try:
            return {"result": response.json()}
        except ValueError:
            raise ValueError("PrecutTool returned a non-JSON result.") from None

    return dispatch
