import json
import shutil

import pytest

from bf_highlight.db import connect
from bf_highlight.export_assets import is_managed_export_asset, persist_prepared_media
from bf_highlight.ffmpeg import iter_videos
from bf_highlight.final_renders import scan_final_renders


def prepared_fixture(tmp_path):
    staging = tmp_path / 'staging'
    source = staging / 'media' / 'hash' / 'clip.mp4'
    source.parent.mkdir(parents=True)
    source.write_bytes(b'synthetic prepared video bytes')
    prepared = staging / 'prepared.json'
    payload = {'project': {'fps': 30}, 'clips': [{'source': str(source), 'source_fps': 120, 'playback_rate': .25, 'source_in': 0, 'source_out': 10, 'event_markers': [{'type': 'kill', 'source_time': 13, 'timeline_time': 28}]}]}
    prepared.write_text(json.dumps(payload))
    return staging, prepared, source, payload


def test_saved_media_remains_after_preflight_cleanup(tmp_path):
    staging, prepared, source, payload = prepared_fixture(tmp_path)
    target = tmp_path / 'exports' / 'Example_export_1.veg'
    persistent = persist_prepared_media(prepared, staging / 'media', target, 1)
    saved = json.loads(persistent.read_text())
    media_path = type(target)(saved['clips'][0]['source'])
    assert media_path.read_bytes() == source.read_bytes()
    assert saved['clips'][0]['source_fps'] == 120
    assert saved['clips'][0]['playback_rate'] == .25
    assert saved['clips'][0]['event_markers'] == payload['clips'][0]['event_markers']
    shutil.rmtree(staging)
    assert persistent.exists() and media_path.exists()
    assert is_managed_export_asset(media_path)
    assert list(iter_videos(tmp_path / 'exports')) == []


def test_managed_media_never_becomes_a_final_render(tmp_path):
    staging, prepared, _, _ = prepared_fixture(tmp_path)
    persist_prepared_media(prepared, staging / 'media', tmp_path / 'exports' / 'Example_export_1.veg', 1)
    db = connect(tmp_path / 'state.sqlite')
    db.execute('UPDATE projects SET render_dirs=? WHERE id=1', (str(tmp_path / 'exports'),))
    db.commit()
    result = scan_final_renders(db, {'paths': {'ffprobe': 'not-needed'}}, 1, max_depth=5)
    assert result['seen'] == 0
    assert db.execute('SELECT COUNT(*) FROM final_renders').fetchone()[0] == 0
    db.close()


def test_persistent_assets_never_overwrite_existing_directory(tmp_path):
    staging, prepared, _, _ = prepared_fixture(tmp_path)
    target = tmp_path / 'exports' / 'Example_export_1.veg'
    existing = target.with_name(target.stem + '_media')
    existing.mkdir(parents=True)
    original = existing / 'owner.txt'
    original.write_text('preserve')
    with pytest.raises(FileExistsError):
        persist_prepared_media(prepared, staging / 'media', target, 1)
    assert original.read_text() == 'preserve'


def test_prepared_source_must_be_inside_owned_staging_media(tmp_path):
    staging, prepared, _, payload = prepared_fixture(tmp_path)
    outside = tmp_path / 'original.mp4'
    outside.write_bytes(b'original')
    payload['clips'][0]['source'] = str(outside)
    prepared.write_text(json.dumps(payload))
    with pytest.raises(ValueError):
        persist_prepared_media(prepared, staging / 'media', tmp_path / 'exports' / 'Example_export_1.veg', 1)
    assert outside.read_bytes() == b'original'
