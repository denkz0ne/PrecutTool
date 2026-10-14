import sys
import os
import threading
import time
import pytest
from bf_highlight.review import combat_runtime
from test_combat_analysis import service


def wait_done(svc):
    for _ in range(200):
        state=svc.setup.status()
        if state['state'] not in ('running','verifying'):return state
        time.sleep(.01)
    raise AssertionError('setup did not complete')


def test_setup_is_explicit_verified_and_preserves_default_disabled(tmp_path,monkeypatch):
    svc,_=service(tmp_path)
    assert svc.setup.status()['state']=='idle'
    model=tmp_path/'model.pt';model.write_bytes(b'synthetic')
    probe=tmp_path/'probe.py';probe.write_text("import json,sys\njson.load(sys.stdin)\nprint(json.dumps({'protocol':1,'ok':True,'result':{'sam2_available':True}}))\n")
    monkeypatch.setattr(combat_runtime,'engine_script',lambda:probe)
    monkeypatch.setattr(svc.setup,'_install',lambda cancel,progress:{'runtime_python':sys.executable,'model_path':str(model)})
    svc.setup.start()
    assert wait_done(svc)['state']=='completed'
    assert svc.settings()['model_path']==str(model)
    assert not svc.settings()['enabled'] and not svc.settings()['auto_after_basic']
    svc.close()


def test_setup_cancel_preserves_original_settings(tmp_path,monkeypatch):
    svc,_=service(tmp_path);started=threading.Event()
    def installer(cancel,progress):
        started.set();cancel.wait(2)
        raise InterruptedError('cancelled')
    monkeypatch.setattr(svc.setup,'_install',installer)
    svc.setup.start();assert started.wait(1)
    with pytest.raises(ValueError):svc.setup.start()
    svc.setup.cancel()
    assert wait_done(svc)['state']=='cancelled'
    assert svc.settings()['runtime_python']==''
    svc.close()


def test_setup_unverified_model_never_updates_settings(tmp_path,monkeypatch):
    svc,_=service(tmp_path)
    monkeypatch.setattr(svc.setup,'_install',lambda cancel,progress:{'runtime_python':sys.executable,'model_path':str(tmp_path/'missing.pt')})
    svc.setup.start()
    assert wait_done(svc)['state']=='failed'
    assert svc.settings()['model_path']==''
    svc.close()


@pytest.mark.skipif(os.name!='nt',reason='Windows owned installer tree')
def test_cancel_actual_owned_powershell_installer_process(tmp_path,monkeypatch):
    svc,_=service(tmp_path)
    engine=tmp_path/'combat_ai_engine.py';engine.write_text('')
    script=tmp_path/'Prepare-CombatAI.ps1'
    pidfile=tmp_path/'installer.pid'
    script.write_text("[IO.File]::WriteAllText('"+str(pidfile).replace("'","''")+"', [string]$PID)\nStart-Sleep -Seconds 60\n")
    monkeypatch.setattr(combat_runtime,'engine_script',lambda:engine)
    svc.setup.start()
    for _ in range(100):
        if pidfile.exists():break
        time.sleep(.02)
    assert pidfile.exists()
    svc.setup.cancel()
    assert wait_done(svc)['state']=='cancelled'
    # Querying the same PID verifies termination without touching other processes.
    import subprocess
    process_id=pidfile.read_text()
    result=subprocess.run(['powershell.exe','-NoProfile','-Command',f"if (Get-Process -Id {process_id} -ErrorAction SilentlyContinue) {{ exit 1 }}"],capture_output=True)
    assert result.returncode==0
    svc.close()
