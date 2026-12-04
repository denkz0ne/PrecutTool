"""Persist validated CPU recommendations for the exact measured workload."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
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


def persist_cpu_calibration(config, report):
    """Keep benchmark evidence separate from the effective CPU setting."""
    if not report["event_count"] or report["recommendation"]["reason"] == "Baseline measurements were inconclusive":
        return False
    options = DecodeOptions(**report["recommendation"]["cpu"])
    if options.adapter is not None:
        raise ValueError("The CPU recommendation cannot specify a GPU adapter")
    path = _profile_file(config, report["codec"], report["width"], report["height"])
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as handle:
            temporary = Path(handle.name)
            json.dump({"schema": 1, "cpu_threads": options.threads, "benchmark": report}, handle, allow_nan=False)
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
