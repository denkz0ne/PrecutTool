"""Editable layout presets persisted in the existing SQLite database."""

import json
from dataclasses import asdict
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from ..layout_geometry import Frame, Rect, resolve_layer

PREFIX = "layout-preset:"
REVISION_PREFIX = "layout-revision:"
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Dimension = Annotated[int, Field(ge=16, le=8192)]
Unit = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class NormalizedRect(BaseModel):
    model_config = ConfigDict(extra="forbid")
    x: Unit
    y: Unit
    width: Unit
    height: Unit

    def rect(self) -> Rect:
        return Rect(self.x, self.y, self.width, self.height)

    @model_validator(mode="after")
    def check_frame_bounds(self):
        self.rect().to_pixels(Frame(100, 100))
        return self


class OutputRect(BaseModel):
    model_config = ConfigDict(extra="forbid")
    x: Annotated[float, Field(ge=-2048, lt=1, allow_inf_nan=False)]
    y: Annotated[float, Field(ge=-2048, lt=1, allow_inf_nan=False)]
    width: Annotated[float, Field(gt=0, le=2048, allow_inf_nan=False)]
    height: Annotated[float, Field(gt=0, le=2048, allow_inf_nan=False)]

    def rect(self) -> Rect:
        return Rect(self.x, self.y, self.width, self.height)

    @model_validator(mode="after")
    def check_visibility(self):
        if self.x + self.width <= 0 or self.y + self.height <= 0:
            raise ValueError("Output layer must intersect the canvas")
        return self


class LayoutLayer(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    id: Title
    name: Title
    role: Literal["main", "overlay"]
    source: NormalizedRect
    destination: OutputRect
    fit: Literal["contain", "cover", "stretch"] = "contain"
    anchor: tuple[Unit, Unit] = (0.5, 0.5)
    opacity: Unit = 1
    enabled: bool = True
    locked: bool = False
    source_aspect: Literal["free", "1:1", "4:3", "16:9", "2:3"] = Field(default="free", alias="sourceAspect")
    scale_basis: Literal["source_pixels"] | None = Field(default=None, alias="scaleBasis")
    destination_scale: Annotated[float, Field(ge=0.01, le=400, allow_inf_nan=False)] = Field(default=100, alias="destinationScale")


class LayoutPreset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Title
    width: Dimension
    height: Dimension
    background: Literal["black", "main_fill", "main_blur"] = "black"
    layers: list[LayoutLayer] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def check_layers(self):
        if len({layer.id for layer in self.layers}) != len(self.layers):
            raise ValueError("Layer IDs must be unique")
        if sum(layer.role == "main" for layer in self.layers) != 1:
            raise ValueError("A layout requires exactly one MAIN layer")
        return self


class PresetEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    preset: LayoutPreset


class LayoutPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_width: Dimension
    source_height: Dimension
    preset: LayoutPreset


def _read(db, preset_id):
    row = db.execute("SELECT value_json FROM app_settings WHERE key = ?", (PREFIX + preset_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Layout preset not found")
    return json.loads(row["value_json"])


def _record_revision(db, item):
    key = f'{REVISION_PREFIX}{item["id"]}:{item["revision"]}'
    db.execute("INSERT INTO app_settings(key, value_json) VALUES (?, ?)", (key, json.dumps(item)))


def install_layout_routes(app, connect_db):
    router = APIRouter(prefix="/api/layouts")

    @router.get("")
    def presets(include_archived: bool = False):
        db = connect_db()
        try:
            items = [
                json.loads(row["value_json"])
                for row in db.execute("SELECT value_json FROM app_settings WHERE key LIKE ?", (PREFIX + "%",))
            ]
            return sorted(
                (item for item in items if include_archived or not item["archived"]),
                key=lambda item: (item["preset"]["name"].casefold(), item["id"]),
            )
        finally:
            db.close()

    @router.post("", status_code=201)
    def create_preset(preset: LayoutPreset):
        preset_id = uuid4().hex
        item = {"id": preset_id, "revision": 1, "archived": False, "preset": preset.model_dump(by_alias=True)}
        db = connect_db()
        try:
            with db:
                db.execute("INSERT INTO app_settings(key, value_json) VALUES (?, ?)", (PREFIX + preset_id, json.dumps(item)))
                _record_revision(db, item)
            return item
        finally:
            db.close()

    @router.post("/preview")
    def preview(request: LayoutPreview):
        preset = request.preset
        source = Frame(request.source_width, request.source_height)
        canvas = Frame(preset.width, preset.height)
        layers = [
            {"id": layer.id, "opacity": layer.opacity,
             **asdict(resolve_layer(source, canvas, layer.source.rect(), layer.destination.rect(), layer.fit, layer.anchor, clip_to_canvas=True))}
            for layer in preset.layers if layer.enabled
        ]
        background = None
        if preset.background != "black":
            main = next(layer for layer in preset.layers if layer.role == "main")
            background = asdict(resolve_layer(source, canvas, main.source.rect(), Rect(0, 0, 1, 1), "cover"))
        return {"width": canvas.width, "height": canvas.height, "layers": layers,
                "background": background, "background_mode": preset.background}

    def update_item(preset_id, revision, preset=None, archived=None):
        db = connect_db()
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                item = _read(db, preset_id)
                if item["revision"] != revision:
                    raise HTTPException(409, "Layout preset changed. Reload before saving.")
                if preset is not None:
                    item["preset"] = preset.model_dump(by_alias=True)
                if archived is not None:
                    item["archived"] = archived
                item["revision"] += 1
                db.execute("UPDATE app_settings SET value_json = ?, updated_at = CURRENT_TIMESTAMP WHERE key = ?",
                           (json.dumps(item), PREFIX + preset_id))
                _record_revision(db, item)
            return item
        finally:
            db.close()

    @router.put("/{preset_id}")
    def update_preset(preset_id: str, edit: PresetEdit):
        return update_item(preset_id, edit.revision, preset=edit.preset)

    @router.get("/{preset_id}/revisions/{revision}")
    def get_revision(preset_id: str, revision: int):
        db = connect_db()
        try:
            row = db.execute("SELECT value_json FROM app_settings WHERE key = ?",
                             (f"{REVISION_PREFIX}{preset_id}:{revision}",)).fetchone()
            if row is None:
                raise HTTPException(404, "Layout revision not found")
            return json.loads(row["value_json"])
        finally:
            db.close()

    @router.post("/{preset_id}/archive")
    def archive_preset(preset_id: str, revision: Annotated[int, Query(ge=1)], archived: bool = True):
        return update_item(preset_id, revision, archived=archived)

    app.include_router(router)
    return {"list": presets, "read": get_revision, "create": create_preset, "update": update_preset, "archive": archive_preset, "preview": preview}
