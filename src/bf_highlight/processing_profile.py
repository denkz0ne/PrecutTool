"""Persist validated CPU recommendations for the exact measured workload."""
from __future__ import annotations

from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from threading import Lock

from . import __version__
from .processing_policy import DecodeOptions, Measurement

_override_lock = Lock()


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
def _installed_display_adapters():
    if os.name != "nt":
        return ()
    import winreg

    adapters = []
    try:
        display_class = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, display_class) as root:
            for index in range(winreg.QueryInfoKey(root)[0]):
                key = winreg.EnumKey(root, index)
                if not (len(key) == 4 and key.isdecimal()):
                    continue
                try:
                    with winreg.OpenKey(root, key) as adapter:
                        device = winreg.QueryValueEx(adapter, "MatchingDeviceId")[0]
                        driver = winreg.QueryValueEx(adapter, "DriverVersion")[0]
                        name = winreg.QueryValueEx(adapter, "DriverDesc")[0]
                        if isinstance(device, str) and isinstance(driver, str) and device and driver:
                            adapters.append((key, device.casefold(), driver, str(name)))
                except OSError:
                    continue
    except OSError:
        return ()
    return tuple(sorted(adapters))


def gpu_fingerprint():
    adapters = _installed_display_adapters()
    return hashlib.sha256(json.dumps(adapters).encode()).hexdigest() if adapters else None


def display_adapter_inventory():
    return [{"name": name, "driver": driver} for _, _, driver, name in _installed_display_adapters()]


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
    _write_json(path, {"schema": 1, "cpu_threads": options.threads, "benchmark": report,
                       "accelerated": accelerated if hardware and gpu and gpu.adapter is not None else None,
                       "gpu_checked": bool(include_gpu), "gpu_fingerprint": hardware})
    return True


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(data, handle, allow_nan=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def load_processing_profile(config, codec, width, height):
    try:
        data = json.loads(_profile_file(config, codec, width, height).read_text(encoding="utf-8"))
        if data["schema"] == 1:
            DecodeOptions(threads=data["cpu_threads"])
            return data
    except (OSError, KeyError, TypeError, ValueError):
        pass
    return None


def _override_file(config, codec, width, height):
    return _profile_file(config, codec, width, height).with_suffix(".override.json")


def _read_override(config, codec, width, height):
    try:
        row = json.loads(_override_file(config, codec, width, height).read_text(encoding="utf-8"))
        if type(row["revision"]) is int and row["revision"] >= 0:
            return row
    except (OSError, KeyError, TypeError, ValueError):
        pass
    return {"revision": 0, "options": None}


def _verified_options(profile):
    if not profile:
        return []
    verified = []
    for row in profile.get("benchmark", {}).get("measurements", []):
        try:
            options = DecodeOptions(**row["options"])
            sample = Measurement(options, tuple(row["seconds"]), row["matches_events"], row["verified_decode"])
            if sample.stable() and (options.adapter is None or
                (profile.get("gpu_fingerprint") and profile["gpu_fingerprint"] == gpu_fingerprint())):
                verified.append(options)
        except (KeyError, TypeError, ValueError):
            continue
    return verified


def _effective_override(config, codec, width, height, profile):
    row = _read_override(config, codec, width, height)
    if row.get("options"):
        try:
            options = DecodeOptions(**row["options"])
            return options if options in _verified_options(profile) else None
        except (ValueError, TypeError):
            return None
    return None


def calibrated_cpu_options(config, codec, width, height):
    profile = load_processing_profile(config, codec, width, height)
    override = _effective_override(config, codec, width, height, profile)
    if override is not None and override.adapter is None:
        return override
    return DecodeOptions(threads=profile["cpu_threads"]) if profile else DecodeOptions()


def calibrated_gpu_options(config, codec, width, height):
    profile = load_processing_profile(config, codec, width, height)
    override = _effective_override(config, codec, width, height, profile)
    if override is not None:
        return override if override.adapter is not None else None
    if not profile or not profile.get("accelerated") or not profile.get("gpu_fingerprint"):
        return None
    if profile["gpu_fingerprint"] != gpu_fingerprint():
        return None
    try:
        options = DecodeOptions(**profile["accelerated"])
        return options if options.adapter is not None else None
    except (TypeError, ValueError):
        return None


def processing_profile_summary(config, codec, width, height):
    profile = load_processing_profile(config, codec, width, height)
    row = _read_override(config, codec, width, height)
    encode = lambda option: {"threads": option.threads, "adapter": option.adapter} if option else None
    return {"workload": {"codec": codec, "width": width, "height": height},
            "revision": row["revision"],
            "override": encode(_effective_override(config, codec, width, height, profile)),
            "verified_options": [encode(item) for item in _verified_options(profile)],
            "cpu": encode(calibrated_cpu_options(config, codec, width, height)),
            "gpu": encode(calibrated_gpu_options(config, codec, width, height))}


def set_processing_override(config, codec, width, height, expected_revision, options):
    with _override_lock:
        current = _read_override(config, codec, width, height)
        if current["revision"] != expected_revision:
            raise ValueError("Processing profile revision changed. Read it again.")
        if options is not None and options not in _verified_options(load_processing_profile(config, codec, width, height)):
            raise ValueError("Choose a candidate verified on this workload and device.")
        row = {"revision": expected_revision + 1,
               "options": {"threads": options.threads, "adapter": options.adapter} if options else None}
        _write_json(_override_file(config, codec, width, height), row)
        return processing_profile_summary(config, codec, width, height)
