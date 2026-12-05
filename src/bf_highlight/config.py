from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from typing import Any

import yaml


ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
DEFAULT_CONFIG = ROOT / "config" / "pipeline.yaml"


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    config_path = Path(path) if path else DEFAULT_CONFIG
    with config_path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    data["_config_path"] = str(config_path)
    data["_root"] = str(config_path.resolve().parent.parent) if path else str(ROOT)
    return data


def project_path(config: dict[str, Any], value: str) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return Path(config["_root"]) / path


PROJECT_RELATIVE_OUTPUTS = "_project_relative_outputs"
PROJECT_OUTPUT_DEFAULTS = {
    "export_dir": "exports",
    "vegas_json": "vegas_selected.json",
    "vegas_project_path": "",
    "render_dirs": "",
}


def uses_project_relative_outputs(project) -> bool:
    return json.loads(project["settings_json"] or "{}").get(PROJECT_RELATIVE_OUTPUTS) is True


def project_work_root(config: dict[str, Any], project) -> Path:
    return project_path(config, project["work_dir"] or f"data/projects/project_{project['id']}")


def resolve_project_output(config: dict[str, Any], project, field: str, value: str) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    if uses_project_relative_outputs(project):
        path = project_work_root(config, project) / path
    elif field in {"export_dir", "vegas_json"}:
        path = project_path(config, value)
    # Older linked projects and render folders were relative to the process directory.
    return Path(os.path.abspath(path))


def project_effective_paths(config: dict[str, Any], project) -> dict[str, str | list[str]]:
    vegas_project = project["vegas_project_path"]
    return {
        **project_export_paths(config, project),
        "work_dir": os.path.abspath(project_work_root(config, project)),
        "vegas_project_path": str(resolve_project_output(config, project, "vegas_project_path", vegas_project)) if vegas_project else "",
        "render_dirs": [
            str(resolve_project_output(config, project, "render_dirs", line.strip()))
            for line in project["render_dirs"].splitlines() if line.strip()
        ],
    }


def project_output_values_for_save(config: dict[str, Any], project, updates: dict[str, str]) -> dict[str, str]:
    values = {field: updates.get(field, project[field]).strip() for field in PROJECT_OUTPUT_DEFAULTS}
    if not uses_project_relative_outputs(project):
        # Keep every untouched legacy destination exactly where prior versions used it.
        effective = project_effective_paths(config, project)
        for field in values:
            if values[field] == project[field].strip():
                previous = effective[field]
                values[field] = "\n".join(previous) if isinstance(previous, list) else previous
    return {field: value or PROJECT_OUTPUT_DEFAULTS[field] for field, value in values.items()}


def project_export_paths(config: dict[str, Any], project) -> dict[str, str]:
    return {
        "export_dir": str(resolve_project_output(config, project, "export_dir", project["export_dir"]))
        if project["export_dir"] else str(project_path(config, "exports")),
        "vegas_json": str(resolve_project_output(config, project, "vegas_json", project["vegas_json"]))
        if project["vegas_json"] else str(project_path(config, config.get("paths", {}).get("vegas_json", "data/vegas_approved_highlights.json"))),
    }
