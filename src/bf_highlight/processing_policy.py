"""Validated FFmpeg job options and evidence-based calibration selection."""

from dataclasses import dataclass
from math import isfinite
from statistics import median


@dataclass(frozen=True)
class DecodeOptions:
    threads: int = 2
    adapter: int | None = None

    def __post_init__(self):
        if type(self.threads) is not int or not 0 <= self.threads <= 16:
            raise ValueError("Decoder threads must be between 0 and 16")
        if self.adapter is not None and (type(self.adapter) is not int or not 0 <= self.adapter <= 31):
            raise ValueError("D3D11VA adapter must be between 0 and 31")

    def input_flags(self) -> list[str]:
        flags = ["-threads", str(self.threads), "-filter_threads", "1"]
        if self.adapter is not None:
            flags.extend(("-hwaccel", "d3d11va", "-hwaccel_device", str(self.adapter)))
        return flags


@dataclass(frozen=True)
class Measurement:
    options: DecodeOptions
    seconds: tuple[float, ...]
    matches_events: bool
    verified_decode: bool = True
    capability_rank: int = 0

    def __post_init__(self):
        if any(not isfinite(value) or value <= 0 for value in self.seconds):
            raise ValueError("Benchmark durations must be finite and positive")

    def stable(self) -> bool:
        return (
            self.matches_events and self.verified_decode and len(self.seconds) >= 3
            and max(self.seconds) <= 1.20 * min(self.seconds)
        )


@dataclass(frozen=True)
class ProcessingPolicy:
    cpu: DecodeOptions
    accelerated: DecodeOptions | None
    reason: str

    def options(self, gpu_enabled: bool) -> DecodeOptions:
        return self.accelerated if gpu_enabled and self.accelerated is not None else self.cpu


def choose_policy(baseline: Measurement, candidates: list[Measurement]) -> ProcessingPolicy:
    """Keep the safe CPU baseline unless repeatable, equivalent results beat it."""
    if baseline.options.adapter is not None:
        raise ValueError("The reference measurement must use software decode")
    if not baseline.stable():
        return ProcessingPolicy(baseline.options, None, "Baseline measurements were inconclusive")
    cpu = min(
        [baseline] + [item for item in candidates if item.options.adapter is None and item.stable()],
        key=lambda item: median(item.seconds),
    )
    if median(cpu.seconds) > median(baseline.seconds) * 0.95:
        cpu = baseline
    eligible = [
        item for item in candidates
        if item.options.adapter is not None and item.stable()
        and median(item.seconds) <= median(cpu.seconds) * 0.85
    ]
    if not eligible:
        return ProcessingPolicy(cpu.options, None, "No verified GPU was at least 15% faster than CPU")
    best = min(median(item.seconds) for item in eligible)
    tied = [item for item in eligible if median(item.seconds) <= best * 1.05]
    gpu = min(tied, key=lambda item: (-item.capability_rank, item.options.adapter))
    return ProcessingPolicy(cpu.options, gpu.options, "Verified GPU benchmark improved on tuned CPU")
