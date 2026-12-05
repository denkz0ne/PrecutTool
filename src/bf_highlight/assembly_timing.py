"""Frame-accurate hard-cut timing for the new export assembly."""

from dataclasses import dataclass
from fractions import Fraction
from typing import Iterable


@dataclass(frozen=True)
class AssemblyClip:
    highlight_id: int
    source_in: Fraction
    source_out: Fraction
    source_fps: Fraction | None
    preserve_frames: bool = False


@dataclass(frozen=True)
class ClipTiming:
    clip: AssemblyClip
    first_frame: int
    end_frame: int
    playback_rate: Fraction


@dataclass(frozen=True)
class AssemblyTiming:
    fps: Fraction
    clips: tuple[ClipTiming, ...]


def plan_timing(clips: Iterable[AssemblyClip], output_fps: Fraction | None = None) -> AssemblyTiming:
    """Keep ordered source timestamps and round only cumulative output cuts.

    An unknown or unreliable source frame rate is represented by None. Such a
    clip requires an explicit output frame rate and can be linked in real time.
    """
    ordered = tuple(clips)
    if not ordered:
        raise ValueError("Select at least one clip for the assembly")
    if output_fps is None:
        known_rates = tuple(clip.source_fps for clip in ordered if clip.source_fps is not None)
        if len(known_rates) != len(ordered):
            raise ValueError("An included clip has an unknown frame rate. Set the output frame rate.")
        output_fps = min(known_rates)
    if output_fps <= 0:
        raise ValueError("Output frame rate must be positive")

    seen = set()
    timeline = Fraction(0)
    first_frame = 0
    planned = []
    for clip in ordered:
        if clip.highlight_id <= 0 or clip.highlight_id in seen:
            raise ValueError(f"Invalid or duplicate highlight ID {clip.highlight_id}")
        seen.add(clip.highlight_id)
        if clip.source_in < 0 or clip.source_out <= clip.source_in:
            raise ValueError(f"Clip {clip.highlight_id} has an invalid source interval")
        if clip.source_fps is not None and clip.source_fps <= 0:
            raise ValueError(f"Clip {clip.highlight_id} has an invalid source frame rate")
        rate = Fraction(1)
        if clip.preserve_frames:
            if clip.source_fps is None:
                raise ValueError(f"Clip {clip.highlight_id} needs a known source FPS to preserve frames")
            rate = min(rate, output_fps / clip.source_fps)
        timeline += (clip.source_out - clip.source_in) / rate
        # Round half up. Rounding the sum rather than every clip duration
        # bounds drift even when a sequence contains thousands of hard cuts.
        end_frame = int(timeline * output_fps + Fraction(1, 2))
        if end_frame == first_frame:
            raise ValueError(f"Clip {clip.highlight_id} occupies no output frame. Extend its trim or raise FPS.")
        planned.append(ClipTiming(clip, first_frame, end_frame, rate))
        first_frame = end_frame
    return AssemblyTiming(output_fps, tuple(planned))
