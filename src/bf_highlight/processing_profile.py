"""Persist validated CPU recommendations for the exact measured workload."""
from __future__ import annotations

from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from . import __version__
from .processing_policy import DecodeOptions


def _workload_key(config, codec, width, height):
    executable = str(config["paths"]["ffmpeg"])
    path = Path(shutil.which(executable) or executable).resolve(strict=True)
    stat = path.stat()
    data = {
        "schema": 1, "app": __version__, "machine": os.environ.get("COMPUTERNAME", ""),
        "cpu": os.environ.get("PROCESSOR_IDENTIFIER", ""), "threads": os.cpu_count(),
        "binary": str(path), "binary_size": stat.st_size, "binary_mtime": stat.st_mtime_ns,
        "workload": [codec, width, height],
        "scan": config.get("scan"), "roi": config.get("roi"), "detection": config.get("detection"),
    }
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


def _profile_file(config, codec, width, height):
    key = _workload_key(config, codec, width, height)
    return Path(config["_root"]) / "data" / "processing-profiles" / f"{key}.json"


@lru_cache(maxsize=1)
def gpu_fingerprint():
    if os.name != "nt":
        return None
    try:
        output = subprocess.check_output(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
             "Get-CimInstance Win32_VideoController | Sort-Object PNPDeviceID | "
             "Select-Object PNPDeviceID, DriverVersion | ConvertTo-Json -Compress"],
            timeout=5, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
        ).strip()
        if output and b"PNPDeviceID" in output and b"DriverVersion" in output:
            return hashlib.sha256(output).hexdigest()
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def persist_cpu_calibration(config, report, *, include_gpu=False):
    """Keep benchmark evidence separate from the effective CPU setting."""
    if not report["event_count"] or report["recommendation"]["reason"] == "Baseline measurements were inconclusive":
        return False
    options = DecodeOptions(**report["recommendation"]["cpu"])
    if options.adapter is not None:
        raise ValueError("The CPU recommendation cannot specify a GPU adapter")
    accelerated = report["recommendation"].get("accelerated") if include_gpu else None
    gpu = DecodeOptions(**accelerated) if accelerated else None
    hardware = gpu_fingerprint() if include_gpu else None
    path = _profile_file(config, report["codec"], report["width"], report["height"])
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as handle:
            temporary = Path(handle.name)
            json.dump({"schema": 1, "cpu_threads": options.threads, "benchmark": report,
                       "accelerated": accelerated if hardware and gpu and gpu.adapter is not None else None,
                       "gpu_checked": bool(include_gpu),
                       "gpu_fingerprint": hardware}, handle, allow_nan=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return True


def calibrated_cpu_options(config, codec, width, height):
    try:
        data = json.loads(_profile_file(config, codec, width, height).read_text(encoding="utf-8"))
        if data["schema"] == 1:
            return DecodeOptions(threads=data["cpu_threads"])
    except (OSError, KeyError, TypeError, ValueError):
        pass
    return DecodeOptions()
