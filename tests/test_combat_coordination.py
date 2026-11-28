import threading

import pytest

from bf_highlight.db import connect
from bf_highlight.review.combat_analysis import CombatService, validate_result
from test_combat_analysis import service


def event_fixture(svc, vid):
    db=connect(svc.database)
    for identity,time,kind in ((11,1,'KILL'),(12,1.2,'KILL'),(13,1.3,'ASSIST')):
        db.execute('INSERT INTO events(id,video_id,timestamp,event_type,confidence,signals_json) VALUES(?,?,?,?,.9,?)',(identity,vid,time,kind,'{}'))
    db.commit();db.close()


def test_batch_source_event_dedup_and_optional_after_basic(tmp_path):
    svc,vid=service(tmp_path);event_fixture(svc,vid)
    assert svc.after_basic(vid)=={'jobs':[],'skipped':True}
    gate=threading.Event();svc.executor.submit(lambda:gate.wait(2))
    try:
        svc.settings({'enabled':True,'auto_after_basic':True})
        first=svc.enqueue_batch({'video_ids':[vid],'event_ids':[11]})
        assert len(first['jobs'])==2
        assert {job['request']['event_id'] for job in first['jobs']}=={11,12}
        assert {job['id'] for job in svc.after_basic(vid)['jobs']}=={job['id'] for job in first['jobs']}
    finally:
        for job in svc.jobs():svc.cancel(job['id'])
        gate.set();svc.close()


def test_batch_invalid_selection_does_not_enqueue_partial_jobs(tmp_path):
    svc,vid=service(tmp_path);event_fixture(svc,vid);svc.settings({'enabled':True})
    with pytest.raises(ValueError):svc.enqueue_batch({'video_ids':[vid],'event_ids':[999]})
    assert svc.jobs()==[];svc.close()


def test_accept_supported_ai_victim_requires_explicit_review_and_manual_null_wins(tmp_path):
    svc,vid=service(tmp_path)
    request={'video_id':vid,'anchor_seconds':1}
    job={'id':'auto','video_id':vid,'state':'completed','request':request,'fingerprint':svc.fingerprint(request),'result':{'victim_name':'Rival','victim_association':'supported','target_association_confident':True},'review':{'state':'proposed','corrections':{}}}
    svc.write('combat_job:auto',job)
    assert svc.accepted_victim(vid,timestamp=1)==''
    svc.review('auto',{'state':'accepted'})
    assert svc.accepted_victim(vid,timestamp=1)=='Rival'
    svc.review('auto',{'state':'accepted','corrections':{'victim_name':None}})
    assert svc.accepted_victim(vid,timestamp=1)==''
    svc.close()


def test_result_no_uncorroborated_identity_or_time_metrics():
    video={'duration':3,'width':140,'height':90}
    result=validate_result({'track':[],'first_visible_seconds':.5,'first_shot_seconds':.8,'victim_name':'Guess','victim_association':'ambiguous','metrics':{'visual_response_to_shot':{'seconds':.3}}},video)
    assert result['victim_name'] is None
    assert result['metrics']=={}
    with pytest.raises(ValueError):validate_result({'track':[{'time_seconds':float('nan'),'box':[0,0,5,5],'confidence':.9}]},video)
    with pytest.raises(ValueError):validate_result({'track':[{'time_seconds':1,'box':[139,0,5,5],'confidence':.9}]},video)


def test_manual_review_preserves_prefiring_and_explicit_unknown(tmp_path):
    svc,vid=service(tmp_path)
    request={'video_id':vid,'anchor_seconds':1}
    result={'first_visible_seconds':.5,'first_shot_seconds':.8,'visibility_transition_confirmed':True,'target_association_confident':True,'metrics':{'visual_response_to_shot':{'seconds':.3}}}
    svc.write('combat_job:ai',{'id':'ai','video_id':vid,'state':'completed','request':request,'fingerprint':svc.fingerprint(request),'result':result,'review':{'state':'proposed','corrections':{}}})
    job=svc.review('ai',{'state':'accepted','corrections':{'first_shot_seconds':.2}})
    assert job['review']['metrics'].get('visual_response_to_shot') is None
    assert job['review']['prefiring']
    job=svc.review('ai',{'state':'accepted','corrections':{'first_visible_seconds':None}})
    assert not job['review']['metrics']
    svc.close()


def test_missing_saved_runtime_remains_repairable(tmp_path):
    import sys
    svc,vid=service(tmp_path)
    svc.write('combat_settings',{'runtime_python':str(tmp_path/'python.exe'),'backend':'sam2'})
    assert svc.settings()['runtime_python'].endswith('python.exe')
    assert not svc.capabilities()['sam2']['available']
    svc.settings({'runtime_python':sys.executable})
    svc.close()


def test_model_replacement_marks_result_stale_without_erasing_manual_review(tmp_path):
    svc,vid=service(tmp_path)
    model=tmp_path/'model.pt';model.write_bytes(b'first')
    svc.settings({'model_path':str(model)})
    request={'video_id':vid,'anchor_seconds':1}
    svc.write('combat_job:model',{'id':'model','video_id':vid,'state':'completed','request':request,'fingerprint':svc.fingerprint(request),'review':{'state':'accepted','corrections':{'victim_name':'Manual'}}})
    model.write_bytes(b'replacement')
    job=svc.get('model')
    assert job['stale'] and job['review']['corrections']['victim_name']=='Manual'
    svc.close()


def test_unknown_or_broken_sidecar_anchors_never_create_metrics():
    video={'duration':3,'width':140,'height':90}
    result=validate_result({'first_visible_seconds':None,'first_shot_seconds':None,'target_association_confident':True,'metrics':{'visual_response_to_shot':{'seconds':0}}},video)
    assert result['metrics']=={}
    with pytest.raises(ValueError):validate_result({'first_shot_seconds':4},video)


def test_rerun_new_ai_identity_is_not_accepted_by_previous_review(tmp_path):
    svc,vid=service(tmp_path);request={'video_id':vid,'anchor_seconds':1}
    original={'id':'old','video_id':vid,'state':'completed','request':request,'fingerprint':svc.fingerprint(request),'result':{'victim_name':'Reviewed','victim_association':'supported','target_association_confident':True},'review':{'state':'proposed','corrections':{}}}
    svc.write('combat_job:old',original);original=svc.review('old',{'state':'accepted'})
    original['result']['victim_name']='NewGuess';svc.write('combat_job:old',original)
    assert svc.accepted_victim(vid,timestamp=1)=='Reviewed'
    svc.review('old',{'state':'accepted'})
    assert svc.accepted_victim(vid,timestamp=1)=='NewGuess'
    svc.close()


def test_clip_batch_resolves_existing_kill_events_only(tmp_path):
    svc,vid=service(tmp_path);event_fixture(svc,vid)
    db=connect(svc.database)
    db.execute("INSERT INTO highlights(id,video_id,start,end,category,confidence,kills_json) VALUES(21,?,1.1,1.4,'kill',.9,'[]')",(vid,));db.commit();db.close()
    gate=threading.Event();svc.executor.submit(lambda:gate.wait(2))
    try:
        svc.settings({'enabled':True})
        batch=svc.enqueue_batch({'clip_ids':[21]})
        assert [job['request']['event_id'] for job in batch['jobs']]==[12]
    finally:
        for job in svc.jobs():svc.cancel(job['id'])
        gate.set();svc.close()


def test_partial_manual_anchor_does_not_confirm_unassociated_automatic_shot(tmp_path):
    svc,vid=service(tmp_path);request={'video_id':vid,'anchor_seconds':1}
    svc.write('combat_job:unsupported',{'id':'unsupported','video_id':vid,'state':'completed','request':request,'fingerprint':svc.fingerprint(request),'result':{'first_shot_seconds':.8,'target_association_confident':False},'review':{'state':'proposed','corrections':{}}})
    job=svc.review('unsupported',{'state':'accepted','corrections':{'lethal_hit_seconds':1}})
    assert job['review']['metrics']=={}
    svc.close()


def test_rerun_preserves_manual_edits_but_changed_ai_requires_new_acceptance(tmp_path):
    svc,vid=service(tmp_path);svc.settings({'enabled':True});request={'video_id':vid,'anchor_seconds':1}
    old={'id':'old','video_id':vid,'state':'completed','request':request,'fingerprint':svc.fingerprint(request),'result':{'victim_name':'OldAI','victim_association':'supported','target_association_confident':True,'first_shot_seconds':.5},'review':{'state':'accepted','corrections':{'first_visible_seconds':.2},'metrics':{'visual_response_to_shot':{'seconds':.3}},'accepted_victim_name':'OldAI'}}
    svc.write('combat_job:old',old)
    gate=threading.Event();svc.executor.submit(lambda:gate.wait(2))
    try:
        new=svc.enqueue({**request,'rerun_job_id':'old'})
        assert new['review']['state']=='proposed'
        assert new['review']['corrections']=={'first_visible_seconds':.2}
        assert 'metrics' not in new['review']
        assert svc.get('old')['review']['state']=='accepted'
        svc.cancel(new['id'])
        new.update(state='completed',result={'victim_name':'NewAI','victim_association':'supported','target_association_confident':True,'first_shot_seconds':.8})
        svc.write('combat_job:'+new['id'],new)
        assert svc.accepted_victim(vid,timestamp=1)=='OldAI'
        svc.review(new['id'],{'state':'accepted'})
        assert svc.accepted_victim(vid,timestamp=1)=='NewAI'
    finally:gate.set();svc.close()


def test_event_binding_cannot_point_at_a_different_encounter(tmp_path):
    svc,vid=service(tmp_path);event_fixture(svc,vid);svc.settings({'enabled':True})
    with pytest.raises(ValueError,match='anchor'):
        svc.enqueue({'video_id':vid,'event_id':11,'anchor_seconds':2})
    assert svc.jobs()==[]
    svc.close()


def test_capability_probe_cache_tracks_assets_and_explicit_refresh(tmp_path,monkeypatch):
    from bf_highlight.review import combat_runtime
    svc,_=service(tmp_path);calls=[]
    def probe(settings):calls.append(settings);return {'sam2':{'available':False}}
    monkeypatch.setattr(combat_runtime,'capabilities',probe)
    svc.capabilities();svc.capabilities()
    assert len(calls)==1
    svc.capabilities(refresh=True)
    assert len(calls)==2
    model=tmp_path/'model.pt';model.write_bytes(b'model');svc.settings({'model_path':str(model)})
    svc.capabilities();assert len(calls)==3
    model.write_bytes(b'changed model');svc.capabilities();assert len(calls)==4
    svc.close()


def test_sam2_job_reports_phase_monotonic_progress_and_duration(tmp_path, monkeypatch):
    svc, vid = service(tmp_path)
    svc.settings({'enabled': True, 'backend': 'sam2'})
    updates = []

    def analyze(settings, request, cancel, progress):
        job = svc.jobs()[0]
        assert job['phase'] == 'prepare'
        assert job['started_at'] > 0
        for value, phase in ((.36, 'load_model'), (.65, 'track'), (.55, 'refine'), (.95, 'verify')):
            progress(value, phase)
            current = svc.get(job['id'])
            updates.append((current['progress'], current['phase']))
        return {'track': []}

    monkeypatch.setattr('bf_highlight.review.combat_analysis.combat_runtime.run_analysis', analyze)
    try:
        job = svc.enqueue({'video_id': vid, 'anchor_seconds': 1})
        svc.executor.submit(lambda: None).result(timeout=5)
        result = svc.get(job['id'])
        assert updates == [(.36, 'load_model'), (.65, 'track'), (.65, 'refine'), (.95, 'verify')]
        assert result['state'] == 'completed'
        assert result['progress'] == 1
        assert result['finished_at'] >= result['started_at']
    finally:
        svc.close()
