"""Reassign source records without rewriting media or the records linked to videos."""

from typing import Annotated

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .export_assembly import KEY, AssemblyDraft

PositiveID = Annotated[int, Field(gt=0)]


class SourceMembership(BaseModel):
    model_config = ConfigDict(extra="forbid")
    video_id: PositiveID
    expected_project_id: PositiveID


class ProjectSourceMove(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sources: list[SourceMembership] = Field(min_length=1, max_length=400)

    @model_validator(mode="after")
    def unique_sources(self):
        if len({source.video_id for source in self.sources}) != len(self.sources):
            raise ValueError("List each source once.")
        return self


def move_sources(db, target_project_id, request):
    by_id = {source.video_id: source.expected_project_id for source in request.sources}
    if target_project_id in by_id.values():
        raise HTTPException(422, "Each source must belong to a different project than the destination.")
    ids = list(by_id)
    placeholders = ",".join("?" for _ in ids)
    origins = sorted(set(by_id.values()))

    with db:
        db.execute("BEGIN IMMEDIATE")
        active = {row["id"] for row in db.execute("SELECT id FROM projects WHERE archived=0")}
        if target_project_id not in active or not active.issuperset(origins):
            raise HTTPException(404, "An active source or destination project was not found.")
        rows = db.execute(
            f"""SELECT id, project_id, recording_time_utc, recording_time_source
                FROM videos WHERE id IN ({placeholders})
                ORDER BY (julianday(recording_time_utc) IS NULL), julianday(recording_time_utc), id""", ids
        ).fetchall()
        if {row["id"]: row["project_id"] for row in rows} != by_id:
            raise HTTPException(409, "At least one source is no longer in its expected project.")
        if db.execute(
            f"""SELECT 1 FROM detection_jobs WHERE video_id IN ({placeholders})
                AND state IN ('queued', 'detecting', 'cancelling') LIMIT 1""", ids
        ).fetchone():
            raise HTTPException(409, "A selected source has a queued or active detection.")
        clip_ids = {row["id"] for row in db.execute(
            f"SELECT id FROM highlights WHERE video_id IN ({placeholders})", ids
        )}
        for origin in origins:
            row = db.execute("SELECT value_json FROM app_settings WHERE key=?", (KEY + str(origin),)).fetchone()
            if row:
                draft = AssemblyDraft.model_validate_json(row["value_json"])
                if any(item.clip_id in clip_ids for item in draft.items):
                    raise HTTPException(409, "Remove the selected clips from the source export draft before moving them.")
            if db.execute(
                "SELECT 1 FROM vegas_export_jobs WHERE project_id=? AND state='started' LIMIT 1", (origin,)
            ).fetchone():
                raise HTTPException(409, "An export is active in a source project.")
        db.execute(f"UPDATE videos SET project_id=? WHERE id IN ({placeholders})", (target_project_id, *ids))
    return {"target_project_id": target_project_id,
            "items": [{**dict(row), "project_id": target_project_id} for row in rows]}
