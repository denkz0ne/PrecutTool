from pathlib import Path
import threading
import numpy as np
import cv2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from bf_highlight.db import connect, upsert_video
from bf_highlight.review.combat_analysis import attach_combat_routes, CombatService, validate_settings
from bf_highlight.review.combat_tracking import track_frames, parse_feed_row


def test_settings_disabled_and_reject_nonfinite():
    assert not validate_settings({})['enabled']
    assert not validate_settings({})['auto_after_basic']
    for value in (float('nan'), float('inf'), -1, True):
        with pytest.raises(ValueError):
            validate_settings({'lookback_seconds':value})


def sequence():
    rng=np.random.default_rng(18)
    texture=rng.integers(0,255,(18,18,3),dtype=np.uint8)
    frames=[]
    for i in range(15):
        frame=np.zeros((90,140,3),dtype=np.uint8)
        frame[32:50,20+i*2:38+i*2]=texture
        frames.append((i/120,frame))
    return frames


def test_real_reverse_forward_tracking_and_censoring():
    result=track_frames(sequence(),{'time_seconds':14/120,'box':[48,32,18,18],'confirmed':True},.8,threading.Event())
    assert len(result['track'])==15
    assert result['first_visible_seconds'] is None
    assert result['left_censored']
    assert result['track'][0]['box'][0]==pytest.approx(20,abs=1)
    assert result['track'][-1]['time_seconds']==pytest.approx(14/120)


def test_occlusion_abstains():
    frames=sequence()
    frames[5]=(5/120,np.zeros_like(frames[5][1]))
    result=track_frames(frames,{'time_seconds':14/120,'box':[48,32,18,18],'confirmed':True},.8,threading.Event())
    assert result['first_visible_seconds'] is None
    assert result['visibility_reason']=='tracking_lost_or_occluded'


def test_role_parsing_never_attaches_victim_to_object():
    row=parse_feed_row('Owner killed Rival',.91,2.3,['Owner'])
    assert row['victim_candidate']=='Rival'
    assert row['owner_kill']
    assert row['association']=='unassigned'
    assert parse_feed_row('Owner assisted Rival',.9,2,['Owner'])['role']=='assist'


def service(tmp_path):
    db=connect(tmp_path/'state.sqlite')
    vid=upsert_video(db,{'path':str(tmp_path/'source.avi'),'sha256':'sample','size_bytes':1,'duration':3,'fps':120,'width':140,'height':90,'video_codec':'mjpeg','audio_codec':'','audio_channels':0})
    db.close()
    return CombatService(tmp_path/'state.sqlite'),vid


def test_disabled_jobs_and_restart_recovery(tmp_path):
    svc,vid=service(tmp_path)
    with pytest.raises(ValueError,match='disabled'):
        svc.enqueue({'video_id':vid,'anchor_seconds':1})
    svc.write('combat_job:old',{'id':'old','state':'running','video_id':vid})
    restarted=CombatService(tmp_path/'state.sqlite')
    assert restarted.get('old')['state']=='interrupted'
    assert restarted.get('old')['error']


def test_review_preserved_and_staleness(tmp_path):
    svc,vid=service(tmp_path)
    request={'video_id':vid,'anchor_seconds':1}
    svc.write('combat_job:x',{'id':'x','state':'completed','video_id':vid,'request':request,'fingerprint':svc.fingerprint(request),'result':{},'review':{'state':'proposed','corrections':{}}})
    svc.review('x',{'state':'accepted','corrections':{'victim_name':'Manual','first_shot_seconds':.8}})
    svc.settings({'enabled':True,'lookback_seconds':3})
    job=svc.get('x')
    assert job['stale']
    assert job['review']['corrections']['victim_name']=='Manual'
    with pytest.raises(ValueError):svc.review('x',{'state':'accepted','corrections':{'first_shot_seconds':float('nan')}})


def test_api_settings_and_validation(tmp_path):
    app=FastAPI()
    attach_combat_routes(app,{'paths':{'database':str(tmp_path/'state.sqlite')}})
    with TestClient(app) as client:
        assert client.get('/api/combat/settings').json()['settings']['enabled'] is False
        assert client.post('/api/combat/settings',json={'settings':{'lookback_seconds':'bad'}}).status_code==422
        assert client.post('/api/combat/jobs',json={'video_id':1,'anchor_seconds':0}).status_code==422
        assert client.get('/api/combat/capabilities').json()['sam2']['available'] is False

def test_actual_decode_120fps_job_and_rerun_manual_corrections(tmp_path):
    import time
    from bf_highlight.review.combat_tracking import decode_window
    svc,vid=service(tmp_path)
    writer=cv2.VideoWriter(str(tmp_path/'source.avi'),cv2.VideoWriter_fourcc(*'MJPG'),120,(140,90))
    assert writer.isOpened()
    for _,frame in sequence():writer.write(frame)
    writer.release()
    decoded=decode_window(tmp_path/'source.avi',0,.13,threading.Event())
    assert len(decoded)==15
    assert decoded[-1][0]==pytest.approx(14/120,abs=.0001)
    svc.settings({'enabled':True})
    request={'video_id':vid,'anchor_seconds':.1,'seed':{'time_seconds':14/120,'box':[48,32,18,18],'confirmed':True}}
    job=svc.enqueue(request)
    for _ in range(100):
        job=svc.get(job['id'])
        if job['state'] not in ('queued','running'):break
        time.sleep(.01)
    assert job['state']=='completed',job
    assert job['result']['first_visible_seconds'] is None
    assert svc.enqueue(request)['id']==job['id']
    svc.review(job['id'],{'state':'accepted','corrections':{'victim_name':'Corrected','first_visible_seconds':.01,'first_shot_seconds':.04}})
    rerun=svc.enqueue({**request,'rerun_job_id':job['id']})
    assert rerun['review']['state']=='proposed'
    assert rerun['review']['corrections']['victim_name']=='Corrected'
    svc.close()


def test_cancelled_queue_does_not_execute_and_settings_stay_independent(tmp_path):
    svc,vid=service(tmp_path)
    gate=threading.Event()
    svc.executor.submit(lambda:gate.wait(2))
    svc.settings({'enabled':True})
    job=svc.enqueue({'video_id':vid,'anchor_seconds':1})
    assert svc.cancel(job['id'])['state']=='cancelled'
    gate.set();svc.close()
    db=connect(tmp_path/'state.sqlite')
    assert db.execute('SELECT count(*) FROM videos').fetchone()[0]==1
    assert db.execute('SELECT count(*) FROM events').fetchone()[0]==0
    assert db.execute('SELECT count(*) FROM highlights').fetchone()[0]==0
    assert db.execute("SELECT value_json FROM app_settings WHERE key='combat_settings'").fetchone()
    db.close()

def test_source_decode_cache_downscales_without_changing_presentation_time(tmp_path):
    from bf_highlight.review.combat_tracking import decode_window
    writer=cv2.VideoWriter(str(tmp_path/'large.avi'),cv2.VideoWriter_fourcc(*'MJPG'),120,(960,540))
    assert writer.isOpened()
    for i in range(5):writer.write(np.zeros((540,960,3),np.uint8))
    writer.release()
    frames=decode_window(tmp_path/'large.avi',0,.1,threading.Event(),16)
    assert frames[0][1].shape[1]==480
    assert frames[-1][0]==pytest.approx(4/120,abs=.0001)

def test_event_replacement_is_stale_without_rebinding_and_preserves_acceptance(tmp_path):
    svc,vid=service(tmp_path)
    db=connect(tmp_path/'state.sqlite')
    db.execute("INSERT INTO events(id,video_id,timestamp,event_type,confidence,signals_json) VALUES(9,?,1,'KILL',.9,'{}')",(vid,))
    db.commit();db.close()
    request={'video_id':vid,'event_id':9,'anchor_seconds':1}
    svc.write('combat_job:event',{'id':'event','state':'completed','video_id':vid,'request':request,'fingerprint':svc.fingerprint(request),'review':{'state':'accepted','corrections':{'victim_name':'Manual'}}})
    db=connect(tmp_path/'state.sqlite')
    db.execute('DELETE FROM events WHERE id=9')
    db.execute("INSERT INTO events(id,video_id,timestamp,event_type,confidence,signals_json) VALUES(10,?,1,'KILL',.9,'{}')",(vid,))
    db.commit();db.close()
    job=svc.get('event')
    assert job['stale']
    assert job['request']['event_id']==9
    assert job['review']['corrections']['victim_name']=='Manual'
    svc.close()

def test_relative_database_uses_config_root(tmp_path,monkeypatch):
    unrelated=tmp_path/'cwd';unrelated.mkdir()
    root=tmp_path/'profile';root.mkdir()
    monkeypatch.chdir(unrelated)
    app=FastAPI()
    svc=attach_combat_routes(app,{'_root':str(root),'paths':{'database':'data/state.sqlite'}})
    assert svc.database==root/'data/state.sqlite'
    assert svc.database.exists()
    assert not (unrelated/'data/state.sqlite').exists()
    svc.close()


@pytest.mark.parametrize('box',[[139,30,10,10],[0,89,10,10],[20,20,0,18],[20,20,18,3],[-1,0,18,18]])
def test_invalid_seed_bounds_rejected_before_queue(tmp_path,box):
    svc,vid=service(tmp_path)
    svc.settings({'enabled':True})
    with pytest.raises(ValueError):
        svc.enqueue({'video_id':vid,'anchor_seconds':1,'seed':{'time_seconds':1,'box':box,'confirmed':True}})
    assert svc.jobs()==[]
    svc.close()


def test_completed_tracking_job_has_no_fabricated_action_metrics(tmp_path):
    import time
    svc,vid=service(tmp_path)
    writer=cv2.VideoWriter(str(tmp_path/'source.avi'),cv2.VideoWriter_fourcc(*'MJPG'),120,(140,90))
    assert writer.isOpened()
    for _,frame in sequence():writer.write(frame)
    writer.release()
    svc.settings({'enabled':True})
    job=svc.enqueue({'video_id':vid,'anchor_seconds':.1,'seed':{'time_seconds':14/120,'box':[48,32,18,18],'confirmed':True}})
    for _ in range(100):
        job=svc.get(job['id'])
        if job['state'] not in ('queued','running'):break
        time.sleep(.01)
    assert job['state']=='completed',job
    result=job['result']
    assert result['metrics']=={}
    for key in ('first_visible_seconds','first_shot_seconds','lethal_hit_seconds','aim_start_seconds','victim_name'):
        assert result[key] is None
    assert not job['review'].get('metrics')
    svc.close()

def test_large_source_track_boxes_return_source_coordinates(tmp_path):
    import time
    svc,vid=service(tmp_path)
    db=connect(tmp_path/'state.sqlite')
    db.execute('UPDATE videos SET width=560,height=360 WHERE id=?',(vid,))
    db.commit();db.close()
    writer=cv2.VideoWriter(str(tmp_path/'source.avi'),cv2.VideoWriter_fourcc(*'MJPG'),120,(560,360))
    assert writer.isOpened()
    for _,frame in sequence():writer.write(cv2.resize(frame,(560,360),interpolation=cv2.INTER_NEAREST))
    writer.release()
    svc.settings({'enabled':True,'minimum_track_confidence':.65})
    job=svc.enqueue({'video_id':vid,'anchor_seconds':.1,'seed':{'time_seconds':14/120,'box':[192,128,72,72],'confirmed':True}})
    for _ in range(100):
        job=svc.get(job['id'])
        if job['state'] not in ('queued','running'):break
        time.sleep(.01)
    assert job['state']=='completed',job
    assert job['result']['tracking_resolution'][0]==480
    assert len(job['result']['track'])==15
    assert job['result']['track'][0]['box'][0]==pytest.approx(80,abs=4)
    assert job['result']['track'][-1]['box'][0]==pytest.approx(192,abs=4)
    assert job['result']['metrics']=={}
    svc.close()

def test_giant_integer_is_validation_error_not_overflow():
    with pytest.raises(ValueError):validate_settings({'lookback_seconds':10**1000})


def test_explicit_completed_rerun_copies_latest_review(tmp_path):
    svc,vid=service(tmp_path)
    svc.settings({'enabled':True})
    request={'video_id':vid,'anchor_seconds':1.0}
    original={'id':'original','video_id':vid,'state':'completed','request':request,'fingerprint':svc.fingerprint(request),'review':{'state':'accepted','corrections':{'victim_name':'Old'}}}
    rerun_request={**request,'rerun_job_id':'original'}
    old_rerun={**original,'id':'old-rerun','request':rerun_request,'fingerprint':svc.fingerprint(rerun_request)}
    svc.write('combat_job:original',original);svc.write('combat_job:old-rerun',old_rerun)
    svc.review('original',{'state':'accepted','corrections':{'victim_name':'Latest'}})
    gate=threading.Event();svc.executor.submit(lambda:gate.wait(2))
    rerun=svc.enqueue(rerun_request)
    assert rerun['id']!='old-rerun'
    assert rerun['review']['corrections']['victim_name']=='Latest'
    assert svc.enqueue(rerun_request)['id']==rerun['id']
    svc.cancel(rerun['id']);gate.set();svc.close()


@pytest.mark.parametrize('corrections',[{'aim_start_seconds':1,'first_shot_seconds':.5},{'aim_start_seconds':1,'lethal_hit_seconds':.5}])
def test_review_validates_chronology_atomically(tmp_path,corrections):
    svc,vid=service(tmp_path)
    svc.write('combat_job:x',{'id':'x','video_id':vid,'state':'completed','request':{'video_id':vid,'anchor_seconds':1},'review':{'state':'accepted','corrections':{'victim_name':'Preserved'}}})
    with pytest.raises(ValueError):svc.review('x',{'state':'accepted','corrections':corrections})
    assert svc.get('x')['review']['corrections']=={'victim_name':'Preserved'}
    svc.close()

def test_accepted_victim_lookup_requires_review_source_identity_and_no_conflict(tmp_path):
    svc,vid=service(tmp_path)
    request={'video_id':vid,'anchor_seconds':1.0}
    job={'id':'a','video_id':vid,'state':'completed','request':request,'fingerprint':svc.fingerprint(request),'review':{'state':'accepted','corrections':{'victim_name':'Confirmed'}}}
    svc.write('combat_job:a',job)
    assert svc.accepted_victim(vid,timestamp=1.0)=='Confirmed'
    assert svc.accepted_victim(vid,timestamp=1.5)==''
    assert svc.accepted_victim(vid+1,timestamp=1.0)==''
    job['review']['state']='proposed';svc.write('combat_job:a',job)
    assert svc.accepted_victim(vid,timestamp=1.0)==''
    job['review']['state']='accepted';svc.write('combat_job:a',job)
    job={**job,'id':'b','review':{'state':'accepted','corrections':{'victim_name':'Competing'}}};svc.write('combat_job:b',job)
    assert svc.accepted_victim(vid,timestamp=1.0)==''
    svc.close()

def test_default_cache_decodes_full_120fps_default_window(tmp_path):
    from bf_highlight.review.combat_tracking import decode_window
    writer=cv2.VideoWriter(str(tmp_path/'full-window.avi'),cv2.VideoWriter_fourcc(*'MJPG'),120,(480,270))
    assert writer.isOpened()
    frame=np.zeros((270,480,3),np.uint8)
    for _ in range(301):writer.write(frame)
    writer.release()
    settings=validate_settings({})
    frames=decode_window(tmp_path/'full-window.avi',0,settings['lookback_seconds']+settings['post_anchor_seconds'],threading.Event(),settings['cache_budget_mb'])
    assert len(frames)==301
    assert frames[-1][0]==pytest.approx(2.5,abs=.0001)

def test_router_lifespan_preserves_existing_app_lifecycle_without_legacy_handler(tmp_path,monkeypatch):
    from contextlib import asynccontextmanager
    events=[]
    @asynccontextmanager
    async def existing_lifespan(app):
        events.append('startup')
        yield
        events.append('shutdown')
    def legacy_unavailable(*args,**kwargs):raise AssertionError('Removed legacy event-handler API was called.')
    monkeypatch.setattr(FastAPI,'add_event_handler',legacy_unavailable,raising=False)
    app=FastAPI(lifespan=existing_lifespan)
    svc=attach_combat_routes(app,{'paths':{'database':str(tmp_path/'state.sqlite')}})
    with TestClient(app) as client:
        assert events==['startup']
        assert not svc.closed
        assert client.get('/api/combat/settings').status_code==200
    assert events==['startup','shutdown']
    assert svc.closed
