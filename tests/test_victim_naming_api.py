import json
from fastapi.testclient import TestClient
from bf_highlight.db import connect, upsert_video, add_highlight, save_app_settings
from bf_highlight.review.app import create_app


def test_explicit_name_uses_only_accepted_current_victim_without_changing_clip(tmp_path):
    database=tmp_path/'state.sqlite';media=tmp_path/'synthetic.mp4';media.write_bytes(b'synthetic')
    db=connect(database)
    vid=upsert_video(db,{'path':str(media),'sha256':'s','size_bytes':9,'duration':30,'fps':120,'width':640,'height':360,'video_codec':'h264','audio_codec':'','audio_channels':0})
    db.execute("INSERT INTO events(video_id,timestamp,event_type,confidence,signals_json) VALUES(?,13,'kill',.9,'{}')",(vid,));event=db.execute('SELECT id FROM events').fetchone()[0]
    clip=add_highlight(db,vid,10,16,'Manual title','selected','kill','Keep notes')
    db.execute('UPDATE highlights SET kills_json=? WHERE id=?',(json.dumps([{'time':13,'type':'kill'}]),clip))
    db.execute('UPDATE videos SET match_snapshot_json=? WHERE id=?',(json.dumps({'map':'Map'}),vid));db.commit()
    save_app_settings(db,{'clip_name_pattern':'{map} {event_type} {victim}'});before=dict(db.execute('SELECT * FROM highlights WHERE id=?',(clip,)).fetchone());db.close()
    config={'_root':str(tmp_path),'paths':{'database':str(database),'export_json':str(tmp_path/'export.json')}}
    app=create_app(config);service=app.state.combat_service
    request={'video_id':vid,'event_id':event,'anchor_seconds':13}
    job={'id':'manual','video_id':vid,'state':'completed','request':request,'fingerprint':service.fingerprint(request),'review':{'state':'proposed','corrections':{'victim_name':'Enemy'}}}
    service.write('combat_job:manual',job)
    with TestClient(app) as client:
        with connect(database) as db:assert db.execute('SELECT category FROM highlights WHERE id=?',(clip,)).fetchone()[0]=='Manual title'
        response=client.post(f'/api/highlights/{clip}/apply-name');assert response.status_code==200;assert response.json()['category']=='Map kill'
        job['review']['state']='accepted';service.write('combat_job:manual',job)
        response=client.post(f'/api/highlights/{clip}/apply-name');assert response.json()['category']=='Map kill Enemy'
        with connect(database) as db:
            after=dict(db.execute('SELECT * FROM highlights WHERE id=?',(clip,)).fetchone())
            assert {k:v for k,v in after.items() if k not in ('category','updated_at')}=={k:v for k,v in before.items() if k not in ('category','updated_at')}
        media.write_bytes(b'changed-source');response=client.post(f'/api/highlights/{clip}/apply-name');assert response.json()['victim']==''
        assert client.post('/api/highlights/99999/apply-name').status_code==404
