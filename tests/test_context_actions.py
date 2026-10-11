import json
from contextlib import closing

from fastapi.testclient import TestClient

from bf_highlight.db import connect, upsert_video, add_highlight
from bf_highlight.review.app import create_app


def test_registered_paths_duplicate_and_event_clip_preserve_original(tmp_path):
    source = tmp_path / 'source.mp4'
    source.write_bytes(b'original bytes')
    path = tmp_path / 'state.sqlite'
    with closing(connect(path)) as db:
        video = upsert_video(db, {'path': str(source), 'sha256': 'fake', 'size_bytes': 14, 'duration': 95, 'fps': 120, 'width': 640, 'height': 360, 'video_codec': 'h264', 'audio_codec': '', 'audio_channels': 0})
        clip = add_highlight(db, video, 80, 95, category='Original', status='selected', tags='manual', notes='Keep')
        db.execute('UPDATE highlights SET approved=1, confidence=0.7,kills_json=? WHERE id=?', (json.dumps([{'time': 94, 'type': 'kill'}]), clip))
        db.execute('INSERT INTO events(video_id,timestamp,event_type,confidence,signals_json) VALUES(?,94,\'kill\',0.8,\'{}\')', (video,))
        db.execute('UPDATE projects SET input_dir=? WHERE id=1', (str(tmp_path),))
        db.commit()
        original = dict(db.execute('SELECT * FROM highlights WHERE id=?', (clip,)).fetchone())
    config = {'_root': str(tmp_path), 'paths': {'database': str(path), 'export_json': str(tmp_path / 'export.json')}}
    with TestClient(create_app(config)) as client:
        for kind, ident, expected in [('video', video, source), ('clip', clip, source), ('project', 1, tmp_path)]:
            response = client.get(f'/api/desktop/items/{kind}/{ident}/path')
            assert response.status_code == 200
            assert response.json()['path'] == str(expected.resolve())
        assert client.get('/api/desktop/items/arbitrary/1/path').status_code == 400
        assert client.get('/api/desktop/items/video/999/path').status_code == 404
        result = client.post(f'/api/highlights/{clip}/duplicate')
        assert result.status_code == 200
        duplicate = result.json()['id']
        assert client.post('/api/highlights/999/duplicate').status_code == 404
        result = client.post(f'/api/videos/{video}/event-clip', json={'time': 94, 'event_type': 'kill'})
        assert result.status_code == 200
        event_clip = result.json()['id']
        for payload in [{'time': -1, 'event_type': 'kill'}, {'time': 200, 'event_type': 'kill'}, {'time': 90, 'event_type': 'invented'}, {'time': 'bad', 'event_type': 'kill'}, {'time': True, 'event_type': 'kill'}]:
            assert client.post(f'/api/videos/{video}/event-clip', json=payload).status_code == 400
        source.unlink()
        assert client.get(f'/api/desktop/items/video/{video}/path').status_code == 404
    with closing(connect(path)) as db:
        assert dict(db.execute('SELECT * FROM highlights WHERE id=?', (clip,)).fetchone()) == original
        copy = dict(db.execute('SELECT * FROM highlights WHERE id=?', (duplicate,)).fetchone())
        for key in ['video_id', 'start', 'end', 'tags', 'notes', 'confidence', 'kills_json']:
            assert copy[key] == original[key]
        assert copy['status'] == 'draft' and copy['approved'] is None
        event = dict(db.execute('SELECT * FROM highlights WHERE id=?', (event_clip,)).fetchone())
        assert (event['start'], event['end']) == (84, 95)
        assert json.loads(event['kills_json']) == [{'time': 94.0, 'type': 'kill'}]
        assert db.execute('SELECT COUNT(*) FROM events').fetchone()[0] == 1


def test_legacy_event_clips_do_not_multiply_markers(tmp_path):
    path = tmp_path / 'legacy.sqlite'
    with closing(connect(path)) as db:
        video = upsert_video(db, {'path': 'synthetic.mp4', 'sha256': 'fake', 'size_bytes': 1, 'duration': 95, 'fps': 120, 'width': 640, 'height': 360, 'video_codec': 'h264', 'audio_codec': '', 'audio_channels': 0})
        for _ in range(2):
            clip = add_highlight(db, video, 80, 95)
            db.execute('UPDATE highlights SET kills_json=? WHERE id=?', (json.dumps([{'time':94,'type':'kill'}, {'time':94,'type':'headshot'}]), clip))
        db.commit()
    config = {'_root': str(tmp_path), 'paths': {'database': str(path), 'export_json': str(tmp_path/'export.json')}}
    with TestClient(create_app(config)) as client:
        for _ in range(3):
            response = client.post(f'/api/videos/{video}/event-clip', json={'time':94,'event_type':'kill'})
            assert response.status_code == 200
            with closing(connect(path)) as db:
                events = json.loads(db.execute('SELECT kills_json FROM highlights WHERE id=?', (response.json()['id'],)).fetchone()[0])
                assert events == [{'time':94.0,'type':'kill'},{'time':94.0,'type':'headshot'}]
