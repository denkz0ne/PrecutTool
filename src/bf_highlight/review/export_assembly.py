"""Persist ordered assembly drafts and resolve their current source clips."""
from __future__ import annotations

from dataclasses import asdict
from fractions import Fraction
import hashlib
import json
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..assembly_timing import AssemblyClip, plan_timing
from ..layout_geometry import Frame, Rect, resolve_layer
from .layout_presets import LayoutPreset, REVISION_PREFIX

PositiveID = Annotated[int, Field(gt=0)]
SourceTime = Annotated[float, Field(ge=0, allow_inf_nan=False)]
KEY = "export-assembly:"
BUILTIN_PRESET_ID = "0" * 32
BUILTIN_PRESET = LayoutPreset.model_validate({
    "name": "Vertical square", "width": 1080, "height": 1920, "background": "main_blur",
    "layers": [{
        "id": "main", "name": "MAIN", "role": "main", "fit": "cover",
        "source": {"x": 0, "y": 0, "width": 1, "height": 1},
        "destination": {"x": 0, "y": 0.21875, "width": 1, "height": 0.5625},
    }],
})


class AssemblyItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    clip_id: PositiveID
    preset_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    preset_revision: PositiveID
    preserve_frames: bool = False
    inherits_layout: bool = False


class AssemblyDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(default=0, ge=0)
    items: list[AssemblyItem] = Field(default_factory=list, max_length=400)
    fps: str | None = Field(default=None, pattern=r"^\d{1,6}(?:/\d{1,6})?$")
    markers: bool = False
    default_preset_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    project_name: str | None = Field(default=None, max_length=120, pattern=r"^[^\x00-\x1f]*$")
    destination: str | None = Field(default=None, max_length=1024, pattern=r"^[^\x00-\x1f]*$")
    output_width: int | None = Field(default=None, ge=16, le=8192)
    output_height: int | None = Field(default=None, ge=16, le=8192)

    @model_validator(mode="after")
    def validate_order(self):
        if len({item.clip_id for item in self.items}) != len(self.items):
            raise ValueError("A clip may only appear once in an assembly")
        if (self.output_width is None) != (self.output_height is None):
            raise ValueError("Set both output width and height, or leave both on Auto")
        if self.fps is not None:
            try:
                valid_fps = 1 <= Fraction(self.fps) <= 240
            except ZeroDivisionError:
                valid_fps = False
            if not valid_fps:
                raise ValueError("Output FPS must be between 1 and 240")
        return self


def _project(db, project_id):
    row = db.execute("SELECT id FROM projects WHERE id = ? AND archived = 0", (project_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Active project not found")


def _draft(db, project_id):
    _project(db, project_id)
    row = db.execute("SELECT value_json FROM app_settings WHERE key = ?", (KEY + str(project_id),)).fetchone()
    return AssemblyDraft.model_validate_json(row["value_json"]) if row else AssemblyDraft()


def _sources_and_layouts(db, project_id, draft):
    sources = []
    layouts = {}
    for item in draft.items:
        row = db.execute(
            """SELECT h.id, h.start, h.end, h.category, h.kills_json, h.status, h.tags, h.notes,
                      v.path, v.fps, v.duration,
                      v.width, v.height, v.audio_channels
               FROM highlights h JOIN videos v ON v.id = h.video_id
               WHERE h.id = ? AND v.project_id = ?""", (item.clip_id, project_id),
        ).fetchone()
        if row is None:
            raise HTTPException(409, f"Clip {item.clip_id} is no longer in this project")
        sources.append(row)
        key = f"{REVISION_PREFIX}{item.preset_id}:{item.preset_revision}"
        if item.preset_id == BUILTIN_PRESET_ID and item.preset_revision == 1:
            layouts[key] = BUILTIN_PRESET
        if key not in layouts:
            record = db.execute("SELECT value_json FROM app_settings WHERE key = ?", (key,)).fetchone()
            if record is None:
                raise HTTPException(409, f"Layout revision for clip {item.clip_id} is unavailable")
            layouts[key] = LayoutPreset.model_validate(json.loads(record["value_json"])["preset"])
    return sources, [layouts[f"{REVISION_PREFIX}{item.preset_id}:{item.preset_revision}"] for item in draft.items]


def resolve_assembly(db, project_id, draft, *, include_manifest=False):
    _project(db, project_id)
    if not draft.items:
        raise HTTPException(422, "Add at least one clip to the assembly")
    rows, layouts = _sources_and_layouts(db, project_id, draft)
    try:
        timing = plan_timing(
            [AssemblyClip(row["id"], Fraction(str(row["start"])), Fraction(str(row["end"])),
                          Fraction(str(row["fps"])).limit_denominator(1001) if row["fps"] else None,
                          item.preserve_frames) for row, item in zip(rows, draft.items)],
            Fraction(draft.fps) if draft.fps is not None else None,
        )
    except (ValueError, ZeroDivisionError) as error:
        raise HTTPException(422, str(error)) from error
    canvas = Frame(draft.output_width or layouts[0].width, draft.output_height or layouts[0].height)
    if any(preset.width * canvas.height != preset.height * canvas.width for preset in layouts):
        raise HTTPException(422, "A layout aspect differs from the assembly output. Choose a matching preset or adapt it in Layout Editor.")
    result = []
    manifest_clips = []
    for row, layout, clip in zip(rows, layouts, timing.clips):
        if row["end"] > row["duration"] + 0.001:
            raise HTTPException(422, f"Clip {row['id']} ends outside of its source")
        try:
            source = Frame(row["width"], row["height"])
        except ValueError as error:
            raise HTTPException(422, f"Source dimensions unavailable for clip {row['id']}") from error
        layers = [
            {"id": layer.id, "name": layer.name, "opacity": layer.opacity,
             **asdict(resolve_layer(source, canvas, layer.source.rect(), layer.destination.rect(), layer.fit, layer.anchor,
                                    clip_to_canvas=not include_manifest, allow_overflow=include_manifest))}
            for layer in layout.layers if layer.enabled
        ]
        main = next(layer for layer in layout.layers if layer.role == "main")
        background = None if layout.background == "black" else asdict(
            resolve_layer(source, canvas, main.source.rect(), Rect(0, 0, 1, 1), "cover")
        )
        markers = []
        event_markers = []
        if draft.markers:
            for event in json.loads(row["kills_json"]):
                raw_position = event.get("time", event.get("timestamp"))
                if raw_position is None:
                    continue
                position = Fraction(str(raw_position))
                if clip.clip.source_in <= position < clip.clip.source_out:
                    frame = min(clip.end_frame - 1, clip.first_frame + int(
                        (position - clip.clip.source_in) * timing.fps / clip.playback_rate + Fraction(1, 2)
                    ))
                    markers.append({"frame": frame, "type": event["type"]})
                    event_markers.append({"timeline_time": float(frame / timing.fps),
                                          "source_time": float(position), "type": event["type"]})
        result.append({
            "id": row["id"], "name": row["category"], "missing": not Path(row["path"]).is_file(),
            "first_frame": clip.first_frame, "end_frame": clip.end_frame, "playback_rate": str(clip.playback_rate),
            "source_in": str(clip.clip.source_in), "source_out": str(clip.clip.source_out),
            "layers": layers, "background": background, "background_mode": layout.background, "markers": markers,
        })
        if include_manifest:
            if result[-1]["missing"]:
                raise HTTPException(422, f"Source file missing for clip {row['id']}")
            try:
                source_stat = Path(row["path"]).stat()
            except OSError as error:
                raise HTTPException(422, f"Source unavailable for clip {row['id']}") from error
            main_index = next(index for index, layer in enumerate(layout.layers) if layer.role == "main")
            layer_slots = {layer.id: index - main_index for index, layer in enumerate(layout.layers)}
            manifest_layers = [{**layer, "track_slot": layer_slots[layer["id"]]} for layer in layers]
            if background:
                manifest_layers.insert(0, {"name": "Layout background", "opacity": 1.0, "track_slot": -100,
                                           "blur": layout.background == "main_blur", **background})
            if not manifest_layers:
                raise HTTPException(422, f"Clip {row['id']} has no visible video layer")
            manifest_clips.append({
                "id": row["id"], "source": row["path"], "category": row["category"],
                "status": row["status"], "tags": row["tags"], "notes": row["notes"],
                "source_width": source.width, "source_height": source.height,
                "source_fps": row["fps"], "audio_channels": row["audio_channels"],
                "source_in": float(clip.clip.source_in), "source_out": float(clip.clip.source_out),
                "timeline_start": float(clip.first_frame / timing.fps),
                "timeline_end": float(clip.end_frame / timing.fps),
                "playback_rate": float(clip.playback_rate),
                "mute_slow_motion_audio": clip.playback_rate != 1,
                "layout": "assembly", "layers": manifest_layers, "event_markers": event_markers,
                "source_size": source_stat.st_size, "source_mtime_ns": source_stat.st_mtime_ns,
            })
    if include_manifest:
        project = {"layout": "assembly", "width": canvas.width, "height": canvas.height,
                   "fps": float(timing.fps), "fps_rational": str(timing.fps)}
        if draft.project_name:
            project["name"] = draft.project_name
        if draft.destination:
            project["destination"] = draft.destination
        return {"project": project, "clips": manifest_clips}
    return {"fps": str(timing.fps), "width": canvas.width, "height": canvas.height,
            "end_frame": timing.clips[-1].end_frame, "items": result}


class AssemblyTrim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: SourceTime
    end: SourceTime
    expected_start: SourceTime
    expected_end: SourceTime


def trim_assembly_clip(db, project_id, clip_id, trim):
    """Update the original clip while preserving all unrelated review data."""
    row = db.execute(
        """SELECT h.start, h.end, v.duration FROM highlights h
           JOIN videos v ON v.id=h.video_id JOIN projects p ON p.id=v.project_id
           WHERE h.id=? AND p.id=? AND p.archived=0""", (clip_id, project_id)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Clip not found in this project")
    if row["start"] != trim.expected_start or row["end"] != trim.expected_end:
        raise HTTPException(409, "Clip bounds changed in Review. Reload the assembly before trimming.")
    if not trim.start < trim.end <= row["duration"]:
        raise HTTPException(422, "Clip bounds must be inside the source and end after start.")
    db.execute("UPDATE highlights SET start=?,end=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
               (trim.start, trim.end, clip_id))
    return {"id": clip_id, "start": trim.start, "end": trim.end}


def manifest_signature(manifest):
    encoded = json.dumps(manifest, sort_keys=True, allow_nan=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def install_assembly_routes(app, connect_db, on_clip_change=None):
    router = APIRouter(prefix="/api/projects/{project_id}/assembly")

    @router.get("")
    def assembly(project_id: int):
        db = connect_db()
        try:
            return _draft(db, project_id)
        finally:
            db.close()

    @router.put("")
    def save(project_id: int, draft: AssemblyDraft):
        db = connect_db()
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                prior = _draft(db, project_id)
                if prior.revision != draft.revision:
                    raise HTTPException(409, "Assembly was changed. Reload before saving.")
                _sources_and_layouts(db, project_id, draft)
                saved = draft.model_copy(update={"revision": prior.revision + 1})
                db.execute(
                    """INSERT INTO app_settings(key, value_json) VALUES (?, ?)
                       ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,
                           updated_at=CURRENT_TIMESTAMP""",
                    (KEY + str(project_id), saved.model_dump_json()),
                )
            return saved
        finally:
            db.close()

    @router.patch("/clips/{clip_id}/trim")
    def trim(project_id: PositiveID, clip_id: PositiveID, bounds: AssemblyTrim):
        db = connect_db()
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                result = trim_assembly_clip(db, project_id, clip_id, bounds)
            if on_clip_change:
                on_clip_change(db)
            return result
        finally:
            db.close()

    @router.post("/preflight")
    def preflight(project_id: int, draft: AssemblyDraft):
        db = connect_db()
        try:
            with db:
                db.execute("BEGIN")
                preview = resolve_assembly(db, project_id, draft)
                if not any(item["missing"] or not (item["layers"] or item["background"]) for item in preview["items"]):
                    manifest = resolve_assembly(db, project_id, draft, include_manifest=True)
                    preview["plan_id"] = manifest_signature(manifest)
                return preview
        finally:
            db.close()

    app.include_router(router)
    return {"read": assembly, "save": save, "preflight": preflight}
