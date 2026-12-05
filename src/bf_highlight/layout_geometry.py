"""Resolve a layout's source and destination rectangles in pixel coordinates.

Coordinates use the top-left origin and fractional pixel edges. Consumers retain
the edges until rasterization, so preview scaling cannot change the saved ROI.
"""

from dataclasses import dataclass
from math import isclose, isfinite
from typing import Literal

Fit = Literal["contain", "cover", "stretch"]


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    width: float
    height: float

    def to_pixels(self, frame: "Frame") -> "Rect":
        if not (
            all(isfinite(value) for value in (self.x, self.y, self.width, self.height))
            and 0 <= self.x < 1 and 0 <= self.y < 1
            and 0 < self.width <= 1 and 0 < self.height <= 1
            and (self.x + self.width <= 1 or isclose(self.x + self.width, 1, abs_tol=1e-12, rel_tol=0))
            and (self.y + self.height <= 1 or isclose(self.y + self.height, 1, abs_tol=1e-12, rel_tol=0))
        ):
            raise ValueError("Normalized rectangle must have positive area and stay inside its frame")
        x, y = self.x * frame.width, self.y * frame.height
        right = min(1, self.x + self.width) * frame.width
        bottom = min(1, self.y + self.height) * frame.height
        return Rect(x, y, right - x, bottom - y)


@dataclass(frozen=True)
class Frame:
    width: int
    height: int
    pixel_aspect: float = 1.0

    def __post_init__(self):
        if (
            type(self.width) is not int or type(self.height) is not int
            or self.width <= 0 or self.height <= 0
            or not isfinite(self.pixel_aspect) or self.pixel_aspect <= 0
        ):
            raise ValueError("Frame dimensions and pixel aspect must be positive")


@dataclass(frozen=True)
class LayerMapping:
    source: Rect
    destination: Rect


def _fit_inside(rect: Rect, aspect: float, anchor: tuple[float, float]) -> Rect:
    width = min(rect.width, rect.height * aspect)
    height = min(rect.height, rect.width / aspect)
    return Rect(
        rect.x + (rect.width - width) * anchor[0],
        rect.y + (rect.height - height) * anchor[1],
        width,
        height,
    )


def resolve_layer(
    source: Frame,
    canvas: Frame,
    roi: Rect,
    box: Rect,
    fit: Fit,
    anchor: tuple[float, float] = (0.5, 0.5),
    *,
    clip_to_canvas: bool = False,
    allow_overflow: bool = False,
) -> LayerMapping:
    """Return the visible sampling area and displayed box for a single layer.

    Contain shrinks the destination within the requested box. Cover clips the
    source within the requested ROI, so it never samples neighboring HUD pixels.
    Stretch keeps both rectangles at their requested bounds.
    """
    if len(anchor) != 2 or not all(0 <= value <= 1 for value in anchor):
        raise ValueError("Anchor must be inside the normalized rectangle")
    crop = roi.to_pixels(source)
    if clip_to_canvas or allow_overflow:
        if not (all(isfinite(value) for value in (box.x, box.y, box.width, box.height))
                and box.width > 0 and box.height > 0):
            raise ValueError("Output rectangle must have finite bounds and positive area")
        destination = Rect(box.x * canvas.width, box.y * canvas.height,
                           box.width * canvas.width, box.height * canvas.height)
    else:
        destination = box.to_pixels(canvas)
    if fit == "contain":
        display_aspect = crop.width * source.pixel_aspect / crop.height
        destination = _fit_inside(destination, display_aspect / canvas.pixel_aspect, anchor)
    elif fit == "cover":
        display_aspect = destination.width * canvas.pixel_aspect / destination.height
        crop = _fit_inside(crop, display_aspect / source.pixel_aspect, anchor)
    elif fit != "stretch":
        raise ValueError("Fit must be contain, cover or stretch")
    if clip_to_canvas:
        x, y = max(0, destination.x), max(0, destination.y)
        right = min(canvas.width, destination.x + destination.width)
        bottom = min(canvas.height, destination.y + destination.height)
        if right <= x or bottom <= y:
            raise ValueError("Output layer must intersect the canvas")
        width, height = right - x, bottom - y
        sx, sy = crop.width / destination.width, crop.height / destination.height
        crop = Rect(crop.x + (x - destination.x) * sx, crop.y + (y - destination.y) * sy,
                    width * sx, height * sy)
        destination = Rect(x, y, width, height)
    return LayerMapping(crop, destination)
