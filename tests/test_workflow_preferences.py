import base64
import json
import logging
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bf_highlight.db import connect
from bf_highlight.detection import iter_score_hud_frames
from bf_highlight.engagement import make_highlights
from bf_highlight.review.app import create_app
from bf_highlight.vegas_bridge import write_vegas_manifest
from bf_highlight.workflow_preferences import validate_detector, validate_export


@pytest.fixture
def workflow_client(tmp_path, monkeypatch):
    path = tmp_path / 'state.sqlite'
    config = {'_root': str(tmp_path), 'paths': {'database': str(path), 'export_json': str(tmp_path / 'export.json')}}
    monkeypatch.setenv('PRECUTTOOL_AUTH_TOKEN', 'workflow-test-token')
    with TestClient(create_app(config), headers={'Authorization': 'Bearer workflow-test-token'}) as client:
        yield client, path
    logger = logging.getLogger(f'bf-highlight-detection-{path}')
    for handler in list(logger.handlers):
        handler.close()
        logger.removeHandler(handler)


def save_scope(client, section, values, project=None):
    return client.post('/api/workflow-preferences', json={'section': section, 'project_id': project, 'values': values})


def test_global_project_inheritance_and_regular_project_save(workflow_client):
    client, path = workflow_client
    assert save_scope(client, 'detector', {'pre_roll': 12}).status_code == 200
    assert save_scope(client, 'detector', {'pre_roll': 8}, project=1).status_code == 200
    assert save_scope(client, 'export', {'marker_labels': {'kill': 'Frag', 'headshot': 'HS'}}).status_code == 200
    assert save_scope(client, 'export', {'marker_labels': {'kill': 'kill'}}, project=1).status_code == 200
    data = client.get('/api/workflow-preferences?project_id=1').json()
    assert data['global_effective']['pre_roll'] == 12
    assert data['effective']['pre_roll'] == 8
    assert data['effective']['post_roll'] == 3
    assert data['effective_export']['marker_labels'] == {'kill': 'kill', 'headshot': 'HS'}
    assert client.post('/api/projects/1', json={'name': 'Renamed', 'settings': {'vegas_fps': 30}}).status_code == 200
    db = connect(path)
    settings = json.loads(db.execute('SELECT settings_json FROM projects WHERE id=1').fetchone()[0])
    db.close()
    assert settings['detector_profile']['pre_roll'] == 8
    assert settings['export_profile']['marker_labels']['kill'] == 'kill'
    assert settings['vegas_fps'] == 30
    assert client.post('/api/workflow-preferences', json={'project_id': 1, 'section': 'detector', 'reset': True}).status_code == 200
    data = client.get('/api/workflow-preferences?project_id=1').json()
    assert data['effective']['pre_roll'] == 12
    assert data['effective_export']['marker_labels']['kill'] == 'kill'


def test_invalid_scope_never_commits(workflow_client):
    client, _ = workflow_client
    assert save_scope(client, 'detector', {'delta_min': .2, 'delta_max': .8}).status_code == 200
    assert save_scope(client, 'detector', {'delta_max': .1}, project=1).status_code == 400
    assert save_scope(client, 'detector', {'roi': [.9, 0, .2, .2]}, project=1).status_code == 400
    assert save_scope(client, 'detector', {'enabled_events': ['assist']}, project=1).status_code == 400
    assert client.post('/api/workflow-preferences', json={'section': [], 'values': {}}).status_code == 400
    data = client.get('/api/workflow-preferences?project_id=1').json()
    assert data['project'] == {}
    assert data['effective']['delta_min'] == .2


def test_numeric_validation_and_marker_controls():
    for values in ({'sample_fps': float('nan')}, {'post_roll': float('inf')}, {'pre_roll': True}, {'enabled_events': ['bot_kill']}, {'roi': [0, 0, 0, 1]}):
        with pytest.raises(ValueError):
            validate_detector(values)
    for values in ({'filename_pattern': '{unknown}'}, {'marker_labels': {'kill': 'bad\nlabel'}}, {'vegas_executable': 'relative.exe'}):
        with pytest.raises(ValueError):
            validate_export(values)


def test_preset_name_with_slash_and_persisted_values(workflow_client):
    client, _ = workflow_client
    value = {'vegas_width': 1080, 'vegas_height': 1920, 'vegas_fps': 30}
    assert client.post('/api/export-presets', json={'name': 'Portrait / 30', 'settings': value}).status_code == 200
    assert client.get('/api/workflow-preferences?project_id=1').json()['presets']['Portrait / 30'] == value
    assert client.post('/api/export-presets', json={'name': 'Bad', 'settings': []}).status_code == 400
    assert client.delete('/api/export-presets/Portrait%20%2F%2030').status_code == 200
    assert client.get('/api/workflow-preferences?project_id=1').json()['presets'] == {}


def test_workflow_frontend_has_no_publishing_actions_or_project_render_override():
    script = (Path(__file__).resolve().parents[1] / 'src/bf_highlight/review/static/workflow-tools.js').read_text(encoding='utf-8')
    for retired in ('Prepare publication', 'openPublishingPreparation', 'savePublishingDraft', 'publishingPreparation', "['publishing", '/publishing', 'renderProjectView=function'):
        assert retired not in script
    for retained in ('saveWorkflowSection', 'saveNamedPreset', 'renderExportWorkspace=function', 'workspacePreset'):
        assert retained in script


@pytest.mark.parametrize('state', ['candidate', 'confirmed'])
def test_cancelled_publishing_routes_leave_historical_drafts_untouched(workflow_client, tmp_path, state):
    client, path = workflow_client
    db = connect(path)
    render_id = db.execute("INSERT INTO final_renders(project_id,path,size_bytes,mtime_ns,duration,width,height,video_codec,state) VALUES(1,?,1,1,95,640,360,'h264',?)", (str(tmp_path / 'final.mp4'), state)).lastrowid
    key = f'publish_draft:{render_id}'
    historical = json.dumps({'render_identity': [1, 'historical.mp4', 1, 1], 'draft': {'title': 'Kept locally', 'platform': 'both'}})
    db.execute('INSERT INTO app_settings(key,value_json) VALUES(?,?)', (key, historical))
    db.commit()
    assert not any('publishing' in route_path for route_path in client.app.openapi()['paths'])
    assert client.get(f'/api/final-renders/{render_id}/publishing').status_code == 404
    assert client.post(f'/api/final-renders/{render_id}/publishing', json={'title': 'Overwrite'}).status_code == 404
    assert client.get(f'/api/final-renders/{render_id}/publishing/download').status_code == 404
    assert save_scope(client, 'detector', {'pre_roll': 12}).status_code == 200
    assert save_scope(client, 'export', {'marker_labels': {'kill': 'Frag'}}, project=1).status_code == 200
    assert client.post('/api/export-presets', json={'name': 'Landscape', 'settings': {'vegas_width': 1920, 'vegas_height': 1080, 'vegas_fps': 60}}).status_code == 200
    assert client.post('/api/settings', json={'settings': {'preview_volume': 0.5}}).status_code == 200
    preferences = client.get('/api/workflow-preferences?project_id=1').json()
    assert preferences['effective']['pre_roll'] == 12
    assert preferences['effective_export']['marker_labels']['kill'] == 'Frag'
    assert preferences['presets']['Landscape']['vegas_fps'] == 60
    assert db.execute('SELECT value_json FROM app_settings WHERE key=?', (key,)).fetchone()[0] == historical
    db.close()


def test_final_render_confirmation_preview_and_thumbnail_remain_available(workflow_client, tmp_path, monkeypatch):
    client, path = workflow_client
    source = tmp_path / 'final.mp4'
    source.write_bytes(b'synthetic-preview-data')
    thumbnail = tmp_path / 'preview.jpg'
    thumbnail.write_bytes(b'synthetic-thumbnail-data')
    calls = []

    def make_thumbnail(video, time, ffmpeg, cache):
        calls.append((video, time))
        return thumbnail

    monkeypatch.setattr('bf_highlight.review.app.source_thumbnail', make_thumbnail)
    db = connect(path)
    render_id = db.execute("INSERT INTO final_renders(project_id,path,size_bytes,mtime_ns,duration,width,height,video_codec,state) VALUES(1,?,1,1,95,640,360,'h264','candidate')", (str(source),)).lastrowid
    db.commit()
    db.close()
    renders = client.get('/api/projects/1/final-renders').json()
    assert renders[0]['id'] == render_id
    assert renders[0]['state'] == 'candidate'
    assert client.post(f'/api/final-renders/{render_id}/state?state=confirmed').status_code == 200
    assert client.get('/api/projects/1/final-renders').json()[0]['state'] == 'confirmed'
    assert client.get(f'/final-renders/{render_id}/media').content == source.read_bytes()
    response = client.get(f'/final-renders/{render_id}/thumbnail')
    assert response.status_code == 200
    assert response.headers['content-type'] == 'image/jpeg'
    assert response.content == thumbnail.read_bytes()
    assert calls[-1][0]['path'] == str(source)
    assert calls[-1][1] == 2
    assert client.get(f'/final-renders/{render_id}/thumbnail?time=15').status_code == 200
    assert calls[-1][1] == 15
    assert client.get(f'/final-renders/{render_id}/thumbnail?time=95').status_code == 200
    assert calls[-1][1] == pytest.approx(94.999)


def test_literal_marker_column_preserves_original_type(tmp_path):
    manifest = tmp_path / 'manifest.json'
    manifest.write_text(json.dumps({'clips': [{'source': 'synthetic.mp4', 'event_markers': [{'source_time': 13, 'timeline_time': 28, 'type': 'headshot', 'label': 'kill', 'confidence': .9}, {'source_time': 14, 'timeline_time': 32, 'type': 'score', 'confidence': .9}]}]}))
    rows = [line.split('\t') for line in write_vegas_manifest(manifest).read_text().splitlines() if line.startswith('MARKER')]
    assert len(rows[0]) == 7 and len(rows[1]) == 6
    assert base64.b64decode(rows[0][4]).decode() == 'headshot'
    assert base64.b64decode(rows[0][6]).decode() == 'kill'


def test_custom_padding_overlap_and_zero_padding_are_bounded():
    events = [{'timestamp': time, 'event_type': kind, 'confidence': .9, 'signals': {}} for time, kind in [(13, 'kill'), (13.5, 'kill'), (14, 'headshot')]]
    clips = make_highlights(1, 95, events, {'scan': {'clip_pre_seconds': 8, 'clip_post_seconds': 4}})
    assert len(clips) == 1 and len(clips[0]['kills']) == 3
    assert clips[0]['start'] == 5 and clips[0]['end'] == 18
    clips = make_highlights(1, 95, [{'timestamp': 95, 'event_type': 'kill', 'confidence': .9, 'signals': {}}], {'scan': {'clip_pre_seconds': 0, 'clip_post_seconds': 0}})
    assert 0 <= clips[0]['start'] < clips[0]['end'] <= 95


def test_vfr_detector_clock_is_media_time_not_nominal_source_frame_index(tmp_path):
    bundled = Path(__file__).resolve().parents[1] / 'dist' / 'ffmpeg' / 'ffmpeg.exe'
    ffmpeg = str(bundled) if bundled.is_file() else shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('FFmpeg is required for actual variable-frame-rate fixture')
    source = tmp_path / 'variable.mkv'
    encoder = os.environ.get('PRECUT_TEST_H264_ENCODER', 'libopenh264')
    subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=320x180:rate=60:duration=1', '-f', 'lavfi', '-i', 'testsrc2=size=320x180:rate=30:duration=1', '-filter_complex', '[0:v][1:v]concat=n=2:v=1:a=0[v]', '-map', '[v]', '-fps_mode', 'vfr', '-enc_time_base', '1:1000', '-c:v', encoder, '-pix_fmt', 'yuv420p', str(source)], check=True, timeout=30)
    ffprobe = str(Path(ffmpeg).with_name('ffprobe.exe' if Path(ffmpeg).suffix.lower() == '.exe' else 'ffprobe'))
    frames = json.loads(subprocess.check_output([ffprobe, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'frame=best_effort_timestamp_time', '-of', 'json', str(source)], timeout=30))['frames']
    times = [float(frame['best_effort_timestamp_time']) for frame in frames]
    steps = {round(right-left, 3) for left, right in zip(times, times[1:])}
    assert .017 in steps and .033 in steps
    config = {'paths': {'ffmpeg': ffmpeg}, 'roi': {'score_hud': [0, 0, 1, 1]}}
    timestamps = [time for time, _ in iter_score_hud_frames(source, config, 320, 180, 'h264', 2)]
    assert timestamps == [0, .5, 1, 1.5]
