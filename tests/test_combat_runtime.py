import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest

from bf_highlight.review import combat_runtime
from bf_highlight.review.combat_analysis import validate_settings


def assets(tmp_path, program):
    model = tmp_path / 'model.pt'
    model.write_bytes(b'synthetic fixture')
    engine = tmp_path / 'engine.py'
    engine.write_text(program, encoding='utf8')
    return {'runtime_python': sys.executable, 'model_path': str(model), 'device': 'cpu', 'timeout_seconds': 5}, engine


def test_optional_settings_are_strict_and_defaults_preserved():
    defaults = validate_settings({})
    assert not defaults['enabled'] and not defaults['auto_after_basic']
    settings = validate_settings({'backend': 'sam2', 'auto_after_basic': True, 'device': 'cuda', 'quality': 'detailed', 'killfeed_roi': [.5, 0, .5, .3]})
    assert settings['quality'] == 'detailed'
    for change in ({'device':'shell'}, {'quality':'random'}, {'killfeed_roi':[.9,0,.5,.5]}, {'runtime_python':'python -c evil'}, {'killfeed_calibrated':1}):
        with pytest.raises(ValueError): validate_settings(change)


def test_calibration_settings_are_normalized_and_bounded():
    settings=validate_settings({'ammo_region':[.7,.8,.2,.1],'muzzle_region':[.4,.3,.2,.3],'ocr_min_confidence':.85,'feed_consensus_frames':3})
    assert settings['feed_consensus_frames']==3
    assert settings['model_config']=='configs/sam2.1/sam2.1_hiera_t.yaml'
    for change in ({'ammo_region':[0,0,2,1]},{'muzzle_region':[0,0,0,.1]},{'feed_consensus_frames':2.5},{'ocr_min_confidence':True}):
        with pytest.raises(ValueError):validate_settings(change)


def test_target_action_calibration_is_explicit_and_resource_bounded():
    settings=validate_settings({'hit_marker_region':[.45,.4,.1,.2],'hit_marker_color_bgr':[255,255,255],'feed_sample_fps':10,'ocr_threads':1})
    assert settings['hit_marker_color_tolerance']==25
    for values in ({'hit_marker_color_bgr':[256,0,0]},{'ocr_threads':0},{'feed_sample_fps':200},{'collapse_persistence_frames':1}):
        with pytest.raises(ValueError):validate_settings(values)


def test_compact_owner_feed_requires_explicit_calibration_settings():
    settings=validate_settings({'owner_feed_compact':True,'local_kill_region':[.745,.245,.125,.075],'ammo_sample_fps':30})
    assert settings['owner_feed_compact']
    assert not validate_settings({})['owner_feed_compact']
    for values in ({'owner_feed_compact':1},{'local_kill_region':[0,0,2,.1]},{'ammo_sample_fps':61}):
        with pytest.raises(ValueError):validate_settings(values)


def test_runtime_missing_assets_abstains(tmp_path):
    with pytest.raises(ValueError, match='model'):
        combat_runtime.run_analysis({'runtime_python':sys.executable,'model_path':str(tmp_path/'missing.pt')}, {}, threading.Event())


def test_protocol_process_returns_result_without_shell(tmp_path):
    settings, engine = assets(tmp_path, "import json,sys\nr=json.load(sys.stdin)\nprint(json.dumps({'protocol':1,'ok':True,'result':{'anchor':r['anchor_seconds']}}))\n")
    result = combat_runtime.run_analysis(settings, {'anchor_seconds':1.25}, threading.Event(), engine_path=engine)
    assert result == {'anchor':1.25}


def test_cancel_terminates_own_process_promptly(tmp_path):
    settings, engine = assets(tmp_path, 'import time\ntime.sleep(60)\n')
    cancel=threading.Event()
    timer=threading.Timer(.15,cancel.set);timer.start()
    started=time.monotonic()
    try:
        with pytest.raises(InterruptedError):combat_runtime.run_analysis(settings, {}, cancel, engine_path=engine)
    finally:timer.cancel()
    assert time.monotonic()-started < 3


def test_protocol_rejects_unbounded_output_and_nonfinite(tmp_path):
    settings, engine = assets(tmp_path, "import sys\nsys.stdin.read()\nprint('x'*2000000)\n")
    with pytest.raises(ValueError,match='output'):combat_runtime.run_analysis(settings, {}, threading.Event(), engine_path=engine, output_limit=4096)
    settings, engine = assets(tmp_path, "import sys\nsys.stdin.read()\nprint('{\"protocol\":1,\"ok\":true,\"result\":{\"value\":NaN}}')\n")
    with pytest.raises(ValueError):combat_runtime.run_analysis(settings, {}, threading.Event(), engine_path=engine)


def test_probe_actual_capabilities_are_not_inferred_from_asset_files(tmp_path):
    settings, engine = assets(tmp_path, "import json,sys\njson.load(sys.stdin)\nprint(json.dumps({'protocol':1,'ok':True,'result':{'sam2_available':False,'cuda_available':False}}))\n")
    assert not combat_runtime.capabilities(settings,engine_path=engine)['sam2']['available']


def test_timeout_is_bounded_and_actionable(tmp_path):
    settings, engine=assets(tmp_path,'import time\ntime.sleep(60)\n')
    settings['timeout_seconds']=1
    with pytest.raises(TimeoutError,match='timed out'):
        combat_runtime.run_analysis(settings,{},threading.Event(),engine_path=engine)


def test_progress_is_structured_and_120fps_metadata_is_preserved(tmp_path):
    settings, engine=assets(tmp_path,"import json,sys\nr=json.load(sys.stdin)\nprint(json.dumps({'progress':.5,'phase':'track'}),file=sys.stderr,flush=True)\nprint(json.dumps({'protocol':1,'ok':True,'result':{'fps':r['video']['fps']}}))\n")
    progress=[]
    result=combat_runtime.run_analysis(settings,{'video':{'fps':120}},threading.Event(),lambda value,phase:progress.append((value,phase)),engine_path=engine)
    assert result['fps']==120 and progress==[(.5,'track')]


@pytest.mark.skipif(os.name!='nt',reason='Windows owned engine child tree')
def test_cancel_kills_nested_engine_decoder_child(tmp_path):
    import subprocess
    child_pid=tmp_path/'decoder.pid'
    code="import pathlib,subprocess,sys,time\np=subprocess.Popen([sys.executable,'-I','-c','import time; time.sleep(60)'])\npathlib.Path("+repr(str(child_pid))+").write_text(str(p.pid))\ntime.sleep(60)\n"
    settings,engine=assets(tmp_path,code);cancel=threading.Event();finished=threading.Event();errors=[]
    def work():
        try:combat_runtime.run_analysis(settings,{},cancel,engine_path=engine)
        except InterruptedError:pass
        except Exception as exc:errors.append(exc)
        finally:finished.set()
    thread=threading.Thread(target=work);thread.start()
    for _ in range(100):
        if child_pid.exists():break
        time.sleep(.02)
    assert child_pid.exists()
    cancel.set();assert finished.wait(4);thread.join();assert not errors
    pid=child_pid.read_text()
    status=subprocess.run(['powershell.exe','-NoProfile','-Command',f"if (Get-Process -Id {pid} -ErrorAction SilentlyContinue) {{ exit 1 }}"],capture_output=True)
    if status.returncode:
        subprocess.run(['taskkill','/PID',pid,'/T','/F'],capture_output=True)
    assert status.returncode==0,'decoder child survived analysis cancellation'
