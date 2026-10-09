from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class VideoInfo:
    id: int | None
    path: Path
    sha256: str
    size_bytes: int
    duration: float
    fps: float
    width: int
    height: int
    video_codec: str
    audio_codec: str
    audio_channels: int | None


@dataclass(frozen=True)
class Event:
    video_id: int
    timestamp: float
    event_type: str
    confidence: float
    signals: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Highlight:
    video_id: int
    start: float
    end: float
    category: str
    confidence: float
    approved: bool | None
    kills: list[Event] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)
