"""Keep VEGAS media references durable and exclude generated assets from scans."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

MARKER = '.precuttool-export-assets.json'
FORMAT = 'precuttool-export-assets-v1'


def is_managed_export_asset(path: Path) -> bool:
    path = Path(path)
    directories = (path, *path.parents) if path.is_dir() else path.parents
    return any(is_managed_export_directory(directory) for directory in directories)


def is_managed_export_directory(directory: Path) -> bool:
    marker = directory / MARKER
    try:
        if marker.stat().st_size <= 4096:
            data = json.loads(marker.read_text(encoding='utf-8'))
            return isinstance(data, dict) and data.get('format') == FORMAT
    except (OSError, ValueError):
        pass
    return False


def persist_prepared_media(prepared_path: Path, staging_media: Path, veg_path: Path, job_id: int) -> Path:
    payload = json.loads(prepared_path.read_text(encoding='utf-8'))
    staging_root = staging_media.resolve()
    assets = veg_path.with_name(veg_path.stem + '_media')
    assets.mkdir(parents=True, exist_ok=False)
    marker = assets / MARKER
    marker.write_text(json.dumps({'format': FORMAT, 'job_id': job_id, 'state': 'preparing'}), encoding='utf-8')
    copied = set()
    for clip in payload.get('clips') or []:
        source = Path(clip['source']).resolve()
        relative = source.relative_to(staging_root)
        destination = assets / relative
        if relative not in copied:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
            copied.add(relative)
        clip['source'] = str(destination.resolve())
    persistent_manifest = assets / 'prepared.json'
    persistent_manifest.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    marker.write_text(json.dumps({'format': FORMAT, 'job_id': job_id, 'state': 'ready'}), encoding='utf-8')
    return persistent_manifest
