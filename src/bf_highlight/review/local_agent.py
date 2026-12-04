"""Local agent tools over the same application services as the desktop API."""
from __future__ import annotations

from contextlib import asynccontextmanager
import json
from typing import Annotated, Any

from fastapi import HTTPException
from pydantic import BaseModel, Field

from .export_assembly import AssemblyTrim

from .. import __version__

MCP_MOUNT = "/agent"
MCP_PATH = f"{MCP_MOUNT}/mcp"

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


def build_local_agent(projects, highlights, queue_status, videos, source_events, *, editor=None, thumbnail=None):
    from mcp.server import MCPServer

    server = MCPServer("PrecutTool")
    permissions = ["projects:read", "sources:read", "clips:read", "events:read", "detection:read"]
    if editor:
        permissions.extend(("clips:trim", "detection:queue"))
    if thumbnail:
        permissions.append("sources:preview")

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
        """List registered sources by ID. Duration is in seconds; local file paths are omitted."""
        fields = ("id", "project_id", "missing", "duration", "fps", "width", "height",
                  "video_codec", "audio_codec", "clip_count", "review_status", "event_count")
        rows = (video for video in videos() if video["project_id"] == project_id)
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

    if editor:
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

    if thumbnail:
        from mcp.server.fastmcp.utilities.types import Image

        @server.tool()
        def preview_source_frame(video_id: PositiveID, time_seconds: Annotated[float, Field(ge=0, le=864000, allow_inf_nan=False)]) -> Image:
            """Return a JPEG preview of a registered source at the requested source time."""
            return Image(data=_invoke(thumbnail, video_id, time_seconds), format="jpeg")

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
        # Keep server-side paths and diagnostic detail out of MCP errors.
        raise ValueError(f"PrecutTool operation failed (HTTP {error.status_code})") from None


def _page(rows, after_id, limit, fields):
    ordered = sorted((row for row in rows if row["id"] > after_id), key=lambda row: row["id"])
    page = ordered[:limit]
    return Page(
        items=[{field: row[field] for field in fields} for row in page],
        next_after_id=page[-1]["id"] if len(ordered) > limit else None,
    )
