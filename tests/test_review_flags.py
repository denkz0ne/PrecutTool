import sqlite3
from contextlib import closing
from pathlib import Path
from fastapi.testclient import TestClient
from bf_highlight.review.app import create_app

from bf_highlight.db import connect, add_highlight, upsert_video, set_review, create_vegas_export_job, finish_vegas_export


def test_rejected_flag_survives_reconnect_and_preserves_clip_data(tmp_path):
    path = tmp_path / 'state.sqlite'
    with closing(connect(path)) as db:
        video = upsert_video(db, {'path': 'synthetic.mp4', 'sha256': 'fake', 'size_bytes': 1, 'duration': 10, 'fps': 120, 'width': 640, 'height': 360, 'video_codec': 'h264', 'audio_codec': '', 'audio_channels': 0})
        clip = add_highlight(db, video, 1, 5, category='Manual title', tags='headshot', notes='Preserve me')
        set_review(db, clip, None, 1, 5, status='rejected')
    with closing(connect(path)) as db:
        row = db.execute('select * from highlights where id=?', (clip,)).fetchone()
        assert row['status'] == 'rejected'
        assert (row['category'], row['tags'], row['notes'], row['start'], row['end']) == ('Manual title', 'headshot', 'Preserve me', 1, 5)


def test_pre_flag_schema_is_backed_up_before_version_upgrade(tmp_path):
    path = tmp_path / 'legacy.sqlite'
    db = sqlite3.connect(path)
    db.execute('create table original_note(value text)')
    db.execute("insert into original_note values('keep')")
    db.execute('pragma user_version=2')
    db.commit(); db.close()
    with closing(connect(path)) as upgraded:
        assert upgraded.execute('pragma user_version').fetchone()[0] == 3
    backups = list((tmp_path / 'backups').glob('*.sqlite'))
    assert len(backups) == 1
    with closing(sqlite3.connect(backups[0])) as original:
        assert original.execute('pragma user_version').fetchone()[0] == 2
        assert original.execute('select value from original_note').fetchone()[0] == 'keep'


def test_flag_endpoint_changes_only_decision_and_validates_input(tmp_path):
    path=tmp_path/'profile.sqlite'
    db=connect(path)
    video=upsert_video(db, {'path':'synthetic.mp4','sha256':'fake','size_bytes':1,'duration':10,'fps':120,'width':640,'height':360,'video_codec':'h264','audio_codec':'','audio_channels':0})
    clip=add_highlight(db,video,1,5,category='Saved title',tags='manual',notes='Saved notes')
    job=create_vegas_export_job(db,1,[clip],{},'synthetic.veg')
    finish_vegas_export(db,job,success=True)
    db.close()
    config={'_root':str(tmp_path),'paths':{'database':str(path),'export_json':str(tmp_path/'export.json')}}
    with TestClient(create_app(config)) as client:
        for state in ['selected','rejected','candidate','draft']:
            assert client.post(f'/api/highlights/{clip}/flag',json={'status':state,'start':8,'notes':'ignore'}).status_code==200
            row=next(row for row in client.get('/api/highlights').json() if row['id']==clip)
            assert (row['status'],row['category'],row['tags'],row['notes'],row['start'],row['end'])==(state,'Saved title','manual','Saved notes',1,5)
            assert row['export_count']==1
        assert client.post(f'/api/highlights/{clip}/flag',json={'status':{}}).status_code==400
        assert client.post('/api/highlights/999/flag',json={'status':'selected'}).status_code==404
