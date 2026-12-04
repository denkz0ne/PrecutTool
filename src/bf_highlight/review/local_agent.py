"""Local agent tools over the same application services as the desktop API."""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Annotated, Any

from pydantic import BaseModel, Field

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


def build_local_agent(projects, highlights, queue_status, videos):
    from mcp.server import MCPServer

    server = MCPServer("PrecutTool")

    @server.tool()
    def get_capabilities() -> Capabilities:
        """Return the PrecutTool version and the permissions of this connection."""
        return Capabilities(version=__version__, permissions=["projects:read", "sources:read", "clips:read", "detection:read"])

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

    app = server.streamable_http_app(stateless_http=True, json_response=True)

    @asynccontextmanager
    async def lifespan(_app):
        async with server.session_manager.run():
            yield

    return app, lifespan


def _page(rows, after_id, limit, fields):
    ordered = sorted((row for row in rows if row["id"] > after_id), key=lambda row: row["id"])
    page = ordered[:limit]
    return Page(
        items=[{field: row[field] for field in fields} for row in page],
        next_after_id=page[-1]["id"] if len(ordered) > limit else None,
    )
