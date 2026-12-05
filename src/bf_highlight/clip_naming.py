from __future__ import annotations

import re
from string import Formatter
from typing import Any


DEFAULT_CLIP_NAME_PATTERN = "{map} - {event_type} - {date} {time}"
CLIP_NAME_FIELDS = frozenset({"map", "game", "event_type", "event_tags", "date", "time", "result", "video", "clip_number"})
_LEGACY_CLIP_NAME_FIELDS = frozenset({"victim"})
_INVALID_WINDOWS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def validate_clip_name_pattern(pattern: Any) -> str:
    if not isinstance(pattern, str):
        raise ValueError("clip_name_pattern must be text")
    if len(pattern) > 500:
        raise ValueError("clip_name_pattern cannot exceed 500 characters")
    try:
        fields = [name for _, name, _, _ in Formatter().parse(pattern) if name is not None]
    except ValueError as exc:
        raise ValueError(f"Invalid clip name placeholder: {exc}") from exc
    unknown = sorted(set(fields) - CLIP_NAME_FIELDS - _LEGACY_CLIP_NAME_FIELDS)
    if unknown:
        raise ValueError(f"Unknown clip name placeholder: {{{unknown[0]}}}")
    return pattern


def format_clip_name(pattern: str, values: dict[str, Any]) -> str:
    validate_clip_name_pattern(pattern)
    safe_values = {key: "" if values.get(key) is None else str(values.get(key, "")) for key in CLIP_NAME_FIELDS}
    safe_values.update(dict.fromkeys(_LEGACY_CLIP_NAME_FIELDS, ""))
    try:
        rendered = pattern.format_map(safe_values)
    except (KeyError, ValueError) as exc:
        raise ValueError(f"Invalid clip name placeholder: {exc}") from exc
    rendered = _INVALID_WINDOWS.sub(" ", rendered)
    rendered = re.sub(r"\s+", " ", rendered).strip().rstrip(". ")
    rendered = re.sub(r"^[. ]+", "", rendered)
    return (rendered or "Clip")[:160].rstrip(". ")
