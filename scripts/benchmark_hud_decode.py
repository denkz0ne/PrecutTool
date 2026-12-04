"""Compare existing FFmpeg decode paths without running OCR or changing settings."""

import argparse
import hashlib
import json
import re
import statistics
import subprocess
import tempfile
import time
from pathlib import Path


def decode(executable, source, crop, fps, seconds, threads, adapter):
    command = [
        executable, "-hide_banner", "-nostdin", "-loglevel", "verbose",
        "-threads", str(threads), "-filter_threads", "1",
    ]
    if adapter is not None:
        command.extend(["-hwaccel", "d3d11va"])
        if adapter != "auto":
            command.extend(["-hwaccel_device", adapter])
    command.extend([
        "-i", str(source), "-t", str(seconds), "-vf", f"crop={crop},fps={fps}",
        "-an", "-sn", "-pix_fmt", "bgr24", "-f", "rawvideo", "pipe:1",
    ])
    with tempfile.TemporaryFile() as log:
        start = time.perf_counter()
        result = subprocess.run(
            command, stdout=subprocess.PIPE, stderr=log, timeout=120, check=False,
        )
        wall = time.perf_counter() - start
        log.seek(0)
        messages = log.read().decode("utf-8", errors="replace")
    frame_bytes = int(crop.split(":")[0]) * int(crop.split(":")[1]) * 3
    frames, remainder = divmod(len(result.stdout), frame_bytes)
    if result.returncode or not frames or remainder:
        raise RuntimeError(f"FFmpeg exit {result.returncode}, {frames} complete frames")
    # A requested hardware option alone does not prove a hardware decode.
    hardware = bool(re.search(r"Reinit context to .*pix_fmt: d3d11\b", messages))
    return {
        "seconds": round(wall, 4), "frames": frames,
        "sha256": hashlib.sha256(result.stdout).hexdigest(),
        "d3d11_decode_observed": hardware,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffmpeg", required=True, help="Selected FFmpeg executable")
    parser.add_argument("--crop", required=True, help="Detector ROI in pixels, W:H:X:Y")
    parser.add_argument("--fps", type=float, default=2)
    parser.add_argument("--seconds", type=float, default=8)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--adapter", action="append", default=[], help="D3D11VA auto or adapter index")
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"[1-9]\d*:[1-9]\d*:\d+:\d+", args.crop):
        parser.error("--crop must be W:H:X:Y with positive width and height")
    if not (0 < args.fps <= 30 and 0 < args.seconds <= 30 and 1 <= args.repeat <= 10):
        parser.error("Use 0 < fps <= 30, 0 < seconds <= 30 and 1 <= repeat <= 10")
    width, height, *_ = map(int, args.crop.split(":"))
    if width * height * 3 * (args.fps * args.seconds + 2) > 128 * 1024**2:
        parser.error("Decrease the crop, sample rate or duration to keep capture below 128 MiB")
    if any(not re.fullmatch(r"auto|\d+", adapter) for adapter in args.adapter):
        parser.error("--adapter must be auto or a numeric index")
    version = subprocess.run(
        [args.ffmpeg, "-version"], capture_output=True, text=True, timeout=10, check=True,
    ).stdout.splitlines()[0]
    candidates = [(f"cpu-{threads}", threads, None) for threads in (2, 4, 8, 0)]
    candidates += [(f"d3d11va-{adapter}", 2, adapter) for adapter in (args.adapter or ["auto"])]
    results = {name: {"runs": []} for name, _, _ in candidates}
    for repetition in range(args.repeat):
        # Rotate the starting point to reduce systematic warm-cache bias.
        offset = repetition % len(candidates)
        for name, threads, adapter in candidates[offset:] + candidates[:offset]:
            try:
                run = decode(args.ffmpeg, args.source, args.crop, args.fps, args.seconds, threads, adapter)
            except (RuntimeError, subprocess.TimeoutExpired) as error:
                results[name]["error"] = str(error) if isinstance(error, RuntimeError) else "FFmpeg timed out"
                continue
            results[name]["runs"].append(run)
    baseline = results["cpu-2"]["runs"]
    reference = {(run["frames"], run["sha256"]) for run in baseline}
    for summary in results.values():
        runs = summary["runs"]
        if runs:
            summary["median_seconds"] = statistics.median(run["seconds"] for run in runs)
            summary["all_runs_match_cpu_bytes"] = len(reference) == 1 and all(
                (run["frames"], run["sha256"]) in reference for run in runs
            )
    print(json.dumps({"ffmpeg": version, "candidates": results}, indent=2))
    return 0 if len(baseline) == args.repeat else 1


if __name__ == "__main__":
    raise SystemExit(main())
