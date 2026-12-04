"""Calibrate with real detector output using an isolated, bounded video excerpt."""
from __future__ import annotations

from dataclasses import asdict
from math import isfinite
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from threading import Timer
import time

from .detection import DetectionCancelled, scan_video
from .engagement import make_highlights
from .ingest import media_info
from .processing_policy import DecodeOptions, Measurement, choose_policy


def _signature(events, duration, config):
    observations = [
        (event["timestamp"], event["event_type"], event["signals"].get("tags", []))
        for event in events
    ]
    clips = make_highlights(1, duration, events, config)
    return observations, [(clip["start"], clip["end"], clip["tags"]) for clip in clips]


def _verified_gpu(ffmpeg, excerpt, adapter):
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "verbose", "-hwaccel", "d3d11va",
         "-hwaccel_device", str(adapter), "-i", str(excerpt), "-frames:v", "4", "-an", "-f", "null", "-"],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=8,
    )
    return result.returncode == 0 and bool(re.search(rb"Reinit context to .*pix_fmt: d3d11\b", result.stderr))


def benchmark_processing(config: dict, source: Path, *, start: float = 0, seconds: float = 12, cancelled=None) -> dict:
    cancelled = cancelled or (lambda: False)
    if cancelled():
        raise DetectionCancelled()
    if not (isfinite(start) and start >= 0 and isfinite(seconds) and 4 <= seconds <= 20):
        raise ValueError("Use a nonnegative start time and a benchmark length between 4 and 20 seconds")
    ffmpeg = config["paths"]["ffmpeg"]
    ffprobe = Path(config["paths"]["ffprobe"])
    baseline = DecodeOptions()
    available = os.cpu_count() or 2
    options = [baseline, DecodeOptions(min(4, available)), DecodeOptions(min(8, available)), DecodeOptions(0)]
    with TemporaryDirectory(prefix="precut-calibration-") as directory:
        excerpt = Path(directory) / "excerpt.mkv"
        subprocess.run(
            [ffmpeg, "-hide_banner", "-nostdin", "-v", "error", "-ss", str(start), "-i", str(source),
             "-t", str(seconds), "-map", "0:v:0", "-c", "copy", str(excerpt)],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=15, check=True,
        )
        info = media_info(ffprobe, excerpt)
        if not 3 <= info["duration"] <= seconds + 15:
            raise ValueError("This excerpt did not produce enough material for calibration")
        if cancelled():
            raise DetectionCancelled()
        if os.name == "nt":
            for index in (0, 1):
                if cancelled():
                    raise DetectionCancelled()
                try:
                    if _verified_gpu(ffmpeg, excerpt, index):
                        options.append(DecodeOptions(adapter=index))
                except subprocess.TimeoutExpired:
                    continue
        scores = {option: [] for option in dict.fromkeys(options)}
        errors: set[DecodeOptions] = set()
        deadline = time.monotonic() + 120
        choices = list(scores)
        for round_index in range(3):
            for option in choices[round_index:] + choices[:round_index]:
                if cancelled():
                    raise DetectionCancelled()
                if option in errors or time.monotonic() >= deadline:
                    continue
                started = time.monotonic()
                run_deadline = min(started + 18, deadline)
                watchdog = None

                def stop_at_deadline(process):
                    nonlocal watchdog
                    watchdog = Timer(max(0, run_deadline - time.monotonic()), process.kill)
                    watchdog.daemon = True
                    watchdog.start()

                run_config = {**config, "_decode_options": option}
                try:
                    events = scan_video(
                        excerpt, 1, run_config, info["duration"], info["width"], info["height"],
                        info["video_codec"], cancelled=lambda: cancelled() or time.monotonic() >= run_deadline,
                        process_started=stop_at_deadline,
                    )
                except (DetectionCancelled, OSError, RuntimeError, subprocess.SubprocessError):
                    if cancelled():
                        raise DetectionCancelled() from None
                    errors.add(option)
                    continue
                finally:
                    if watchdog:
                        watchdog.cancel()
                scores[option].append((time.monotonic() - started, _signature(events, info["duration"], config)))
        reference = scores[baseline][0][1] if scores[baseline] else ([], [])
        measurements = [
            Measurement(
                option, tuple(seconds for seconds, _ in runs),
                option not in errors and bool(reference[0]) and all(signature == reference for _, signature in runs),
            )
            for option, runs in scores.items()
        ]
        return {
            "ffmpeg": Path(shutil.which(str(ffmpeg)) or str(ffmpeg)).name,
            "codec": info["video_codec"], "width": info["width"], "height": info["height"],
            "event_count": len(reference[0]),
            "measurements": [asdict(item) for item in measurements],
            "recommendation": asdict(choose_policy(measurements[0], measurements[1:])),
        }
