"""Local agent tools over the same application services as the desktop API."""
from contextlib import asynccontextmanager
import json
from typing import Annotated, Any, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .export_assembly import AssemblyDraft, AssemblyTrim
from .layout_presets import LayoutPreset, PresetEdit
from .project_sources import ProjectSourceMove
from .agent_operations import operation_catalog

from .. import __version__

MCP_MOUNT = "/agent"
MCP_PATH = f"{MCP_MOUNT}/mcp"

PresetID = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
PositiveID = Annotated[int, Field(gt=0)]
Cursor = Annotated[int, Field(ge=0)]
PageSize = Annotated[int, Field(ge=1, le=100)]


class Page(BaseModel):
    items: list[dict[str, Any]]
    next_after_id: int | None


class Capabilities(BaseModel):
    version: str
    permissions: list[str]


class QueueStatus(BaseModel):
    paused: bool
    queued: int
    active: int


class DecodeOverride(BaseModel):
    model_config = ConfigDict(extra="forbid")
    threads: Annotated[int, Field(ge=0, le=16, strict=True)]
    adapter: Annotated[int, Field(ge=0, le=31, strict=True)] | None = None


def build_local_agent(projects, highlights, queue_status, videos, source_events, layouts, assemblies, *, editor=None, management=None, thumbnail=None, doctor=None, performance=None, database=None, host=None, logs=None):
    from mcp.server import MCPServer

    server = MCPServer("PrecutTool")
    permissions = ["app:full_control"]

    @server.tool()
    def get_capabilities() -> Capabilities:
        """Return the PrecutTool version and the permissions of this connection."""
        return Capabilities(version=__version__, permissions=permissions)

    @server.tool()
    def list_projects(after_id: Cursor = 0, limit: PageSize = 25) -> Page:
        """List active projects and review counts by ascending ID."""
        fields = ("id", "name", "video_count", "clip_count", "selected_seconds", "done_videos")
        return _page(projects(), after_id, limit, fields)

    @server.tool()
    def list_sources(project_id: PositiveID, after_id: Cursor = 0, limit: PageSize = 25) -> Page:
        """List registered sources by ID, including their local paths and metadata. Duration is in seconds."""
        fields = ("id", "project_id", "path", "missing", "duration", "fps", "width", "height",
                  "video_codec", "audio_codec", "clip_count", "review_status", "event_count", "recording_time_utc", "recording_time_source")
        rows = (
            {**video, "path": video.get("path", video.get("source", ""))}
            for video in videos()
            if video["project_id"] == project_id
        )
        return _page(rows, after_id, limit, fields)

    @server.tool()
    def list_clips(project_id: PositiveID, after_id: Cursor = 0, limit: PageSize = 25) -> Page:
        """List clips in a project. Clip start/end use source seconds."""
        fields = ("id", "video_id", "project_id", "start", "end", "category", "status",
                  "export_count", "tags", "notes", "confidence", "approved", "kills")
        rows = (clip for clip in highlights() if clip["project_id"] == project_id)
        return _page(rows, after_id, limit, fields)

    @server.tool()
    def get_detection_queue_status() -> QueueStatus:
        """Report whether detection is paused and count queued and active jobs."""
        return QueueStatus(**queue_status())

    @server.tool()
    def list_source_events(video_id: PositiveID, after_id: Cursor = 0, limit: PageSize = 25) -> Page:
        """List events by ID. Timestamp is in seconds from the source start."""
        events = _invoke(source_events, video_id)
        return _page(events, after_id, limit, ("id", "timestamp", "event_type", "confidence"))

    @server.tool()
    def list_layout_presets(after_id: PresetID | None = None, limit: PageSize = 25) -> dict[str, Any]:
        """List active preset names, dimensions and revisions in ID order."""
        rows = sorted(_invoke(layouts["list"]), key=lambda item: item["id"])
        rows = [item for item in rows if after_id is None or item["id"] > after_id]
        items = [{"id": item["id"], "revision": item["revision"],
                  **{field: item["preset"][field] for field in ("name", "width", "height")}}
                 for item in rows[:limit]]
        return {"items": items, "next_after_id": items[-1]["id"] if len(rows) > limit else None}

    @server.tool()
    def read_layout_revision(preset_id: PresetID, revision: PositiveID) -> dict[str, Any]:
        """Read a specific stored layout revision, even if it is now archived."""
        return _invoke(layouts["read"], preset_id, revision)

    @server.tool()
    def read_assembly(project_id: PositiveID) -> AssemblyDraft:
        """Read a project’s saved ordered assembly draft without exporting."""
        return _invoke(assemblies["read"], project_id)

    if management:
        @server.tool()
        def relink_source(video_id: PositiveID, replacement_path: Annotated[str, Field(min_length=1, max_length=1024)]) -> dict[str, Any]:
            """Update the path of a missing source after validating its size and SHA-256. Keeps the same video and project."""
            response = _invoke(management["relink"], video_id, replacement_path)
            return {"ok": True, "video_id": json.loads(response.body)["video_id"]}

        @server.tool()
        def move_project_sources(target_project_id: PositiveID, move: ProjectSourceMove) -> dict[str, Any]:
            """Move registered video records between projects, preserving media paths, clips, and events. Requires expected origin project IDs."""
            return _invoke(management["move_sources"], target_project_id, move)

        @server.tool()
        def list_app_operations() -> dict[str, Any]:
            """List the allowlisted desktop application operations supported by this management session."""
            return operation_catalog()

        @server.tool()
        async def run_app_operation(
            operation: Annotated[str, Field(min_length=1, max_length=80)],
            project_id: PositiveID | None = None,
            record_id: PositiveID | None = None,
            proposal_id: PositiveID | None = None,
            preset_id: PresetID | None = None,
            preset_name: Annotated[str, Field(min_length=1, max_length=128)] | None = None,
            preflight_token: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{32,128}$")] | None = None,
            kind: Literal["video", "clip", "render", "project"] | None = None,
            query: dict[str, str | int | float | bool | list[str]] | None = None,
            payload: dict[str, Any] | None = None,
            output_path: Annotated[str, Field(min_length=1, max_length=2048)] | None = None,
            overwrite: bool = False,
        ) -> dict[str, Any]:
            """Run a named UI operation through the same validated application API. Calling this tool is the explicit authorization for that operation."""
            arguments = {"project_id": project_id, "record_id": record_id, "proposal_id": proposal_id,
                         "preset_id": preset_id, "preset_name": preset_name,
                         "preflight_token": preflight_token, "kind": kind}
            supplied = {key: value for key, value in arguments.items() if value is not None}
            return await management["dispatch"](operation, supplied, query, payload, output_path, overwrite)

        @server.tool()
        async def call_application_api(
            method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"],
            path: Annotated[str, Field(min_length=5, max_length=2048)],
            query: dict[str, str | int | float | bool | list[str]] | None = None,
            payload: dict[str, Any] | None = None,
            output_path: Annotated[str, Field(min_length=1, max_length=2048)] | None = None,
            overwrite: bool = False,
        ) -> dict[str, Any]:
            """Call any registered PrecutTool /api route using its normal validation and services. This covers complete UI parity, including new routes."""
            result = await management["request"](method, path, query, payload, output_path, overwrite)
            return {"result": result}

    if editor:
        @server.tool()
        def save_assembly(project_id: PositiveID, draft: AssemblyDraft) -> AssemblyDraft:
            """Save an ordered assembly draft if its revision is current. Does not export."""
            return _invoke(assemblies["save"], project_id, draft)

        @server.tool()
        def create_layout_preset(preset: LayoutPreset) -> dict[str, Any]:
            """Create a validated new layout without altering existing presets."""
            return _invoke(layouts["create"], preset)

        @server.tool()
        def update_layout_preset(preset_id: PresetID, edit: PresetEdit) -> dict[str, Any]:
            """Save a new preset revision if the supplied revision is current."""
            return _invoke(layouts["update"], preset_id, edit)

        @server.tool()
        def trim_clip(project_id: PositiveID, clip_id: PositiveID, bounds: AssemblyTrim) -> dict[str, Any]:
            """Update the original clip range in source seconds if its expected bounds still match."""
            return _invoke(editor["trim"], project_id, clip_id, bounds)

        @server.tool()
        def queue_detection(video_id: PositiveID) -> dict[str, Any]:
            """Queue source detection. Existing detections are reviewed as a proposal."""
            return json.loads(_invoke(editor["detect"], video_id).body)

        @server.tool()
        def cancel_detection(video_id: PositiveID) -> dict[str, Any]:
            """Cancel the queued or running detection job for this source."""
            return json.loads(_invoke(editor["cancel"], video_id).body)

        @server.tool()
        def set_clip_review_flag(clip_id: PositiveID, status: Literal["draft", "candidate", "selected", "rejected"]) -> dict[str, Any]:
            """Set an explicit Review flag on a clip without changing its bounds, tags or notes."""
            return _invoke(editor["flag"], clip_id, {"status": status})

    if performance:
        @server.tool()
        def get_processing_profile(video_id: PositiveID) -> dict[str, Any]:
            """Read the measured decoder candidates and effective override for this source workload."""
            return _invoke(performance["read"], video_id)

        @server.tool()
        def update_processing_profile(video_id: PositiveID, expected_revision: Cursor, options: DecodeOverride | None) -> dict[str, Any]:
            """Select a measured candidate for the next job, or omit the override by passing null."""
            return _invoke(performance["update"], video_id, expected_revision, options)

    if doctor:
        @server.tool()
        def get_processing_diagnostics() -> dict[str, Any]:
            """Report local detector and runtime health without paths, secrets or media."""
            return _invoke(doctor)

    if thumbnail:
        from mcp.server.mcpserver import Image

        @server.tool()
        def preview_source_frame(video_id: PositiveID, time_seconds: Annotated[float, Field(ge=0, le=864000, allow_inf_nan=False)]) -> Image:
            """Return a JPEG preview of a registered source at the requested source time."""
            return Image(data=_invoke(thumbnail, video_id, time_seconds), format="jpeg")

    if database:
        @server.tool()
        def list_database_files() -> dict[str, Any]:
            """List the active database and application-managed backups with sizes and integrity status."""
            return _invoke(database["list_files"])

        @server.tool()
        def query_database(
            sql: Annotated[str, Field(min_length=1, max_length=20000)],
            parameters: list[Any] | None = None,
            database_path: Annotated[str, Field(min_length=1, max_length=2048)] | None = None,
            limit: Annotated[int, Field(ge=1, le=10000)] = 1000,
        ) -> dict[str, Any]:
            """Run one read-only query on the active database or an explicitly supplied local SQLite file."""
            return _invoke(database["query"], sql, parameters or [], database_path, limit)

        @server.tool()
        def execute_database_sql(
            sql: Annotated[str, Field(min_length=1, max_length=20000)],
            parameters: list[Any] | None = None,
            database_path: Annotated[str, Field(min_length=1, max_length=2048)] | None = None,
        ) -> dict[str, Any]:
            """Execute one SQLite write or schema statement after backing up the selected database."""
            return _invoke(database["execute"], sql, parameters or [], database_path)

        @server.tool()
        def execute_database_batch(
            statements: list[dict[str, Any]],
            database_path: Annotated[str, Field(min_length=1, max_length=2048)] | None = None,
        ) -> dict[str, Any]:
            """Execute up to 100 parameterized SQLite statements atomically after backing up the selected database."""
            return _invoke(database["execute_batch"], statements, database_path)

    if host:
        @server.tool()
        async def restore_database_backup(source_path: Annotated[str, Field(min_length=1, max_length=2048)]) -> dict[str, Any]:
            """Restore the selected SQLite backup through the desktop's stop, snapshot, rollback and health-check workflow."""
            return await _invoke_async(host, "restore_database", {"source_path": source_path})

        @server.tool()
        async def clear_temporary_cache() -> dict[str, Any]:
            """Clear Chromium and temporary session caches without touching media or project data."""
            return await _invoke_async(host, "clear_temporary_cache", {})

        @server.tool()
        async def reveal_library_item(kind: Literal["video", "clip", "render", "project"], record_id: PositiveID) -> dict[str, Any]:
            """Open the registered file or folder in Windows Explorer."""
            return await _invoke_async(host, "reveal_library_item", {"kind": kind, "record_id": record_id})

        @server.tool()
        async def restart_application() -> dict[str, Any]:
            """Restart PrecutTool and its local backend."""
            return await _invoke_async(host, "restart_application", {})

    if logs:
        @server.tool()
        def list_application_logs() -> dict[str, Any]:
            """List available application logs and SQLite activity history sources."""
            return _invoke(logs["list"])

        @server.tool()
        def read_application_log(
            name: Annotated[str, Field(min_length=1, max_length=128)],
            offset: Annotated[int, Field(ge=0)] = 0,
            limit: Annotated[int, Field(ge=1, le=1000)] = 250,
        ) -> dict[str, Any]:
            """Read a bounded range from an application log by its listed name."""
            return _invoke(logs["read"], name, offset, limit)

    app = server.streamable_http_app(stateless_http=True, json_response=True)

    @asynccontextmanager
    async def lifespan(_app):
        async with server.session_manager.run():
            yield

    return app, lifespan


def _invoke(service, *args):
    try:
        return service(*args)
    except HTTPException as error:
        raise ValueError(f"PrecutTool operation failed (HTTP {error.status_code}): {error.detail}") from None


async def _invoke_async(service, action, arguments):
    try:
        return await service(action, arguments)
    except HTTPException as error:
        raise ValueError(f"PrecutTool operation failed (HTTP {error.status_code}): {error.detail}") from None


def _page(rows, after_id, limit, fields):
    ordered = sorted((row for row in rows if row["id"] > after_id), key=lambda row: row["id"])
    page = ordered[:limit]
    return Page(
        items=[{field: row[field] for field in fields} for row in page],
        next_after_id=page[-1]["id"] if len(ordered) > limit else None,
    )
