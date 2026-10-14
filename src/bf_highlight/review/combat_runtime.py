"""Bounded structured IPC with the optional, explicitly provisioned AI runtime."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import threading
import time


def engine_script():
    root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[3]))
    return root / 'scripts' / 'combat_ai_engine.py'


def _assets(settings):
    runtime = Path(settings.get('runtime_python', ''))
    model = Path(settings.get('model_path', ''))
    if not model.is_file():
        raise ValueError('SAM2 model is missing. Provision the optional model explicitly in Settings.')
    if not runtime.is_file() or runtime.suffix.lower() not in ('.exe', '') or not runtime.name.lower().startswith('python'):
        raise ValueError('Select an existing Python runtime executable for optional combat analysis.')
    return runtime.resolve(), model.resolve()


def terminate_owned_process(process):
    """Kill only this spawned process tree, including decoder/installer children."""
    if process.poll() is not None:return
    if os.name=='nt':
        try:
            subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),timeout=5)
        except (OSError,subprocess.TimeoutExpired):process.kill()
    else:process.terminate()
    try:process.wait(timeout=2)
    except subprocess.TimeoutExpired:process.kill();process.wait(timeout=2)


def run_analysis(settings, request, cancel, progress=None, *, engine_path=None, output_limit=8 * 1024 * 1024):
    """Run only our child; no shell, model download, unbounded pipe, or shared kill."""
    runtime, model = _assets(settings)
    engine = Path(engine_path or engine_script()).resolve()
    if not engine.is_file():raise ValueError('The shipped combat AI engine is missing; repair the application installation.')
    if cancel.is_set():raise InterruptedError('Analysis cancelled.')
    payload = {**request, 'protocol': 1, 'settings': {**settings, 'model_path': str(model)}}
    encoded = json.dumps(payload, allow_nan=False).encode('utf8')
    if len(encoded) > 1024 * 1024:raise ValueError('Combat request exceeds protocol resource limits.')
    child = subprocess.Popen([str(runtime), '-I', str(engine)], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    output = bytearray(); overflow = threading.Event()
    def stdout_reader():
        while chunk := child.stdout.read(65536):
            if len(output) + len(chunk) > output_limit:overflow.set();break
            output.extend(chunk)
    def stderr_reader():
        # Ignore non-protocol diagnostics, retaining no potentially private paths.
        while line := child.stderr.readline(4097):
            if len(line) > 4096:continue
            if progress is None:continue
            try:
                item=json.loads(line)
                value=item.get('progress')
                if isinstance(value,(int,float)) and not isinstance(value,bool) and 0 <= value <= 1:
                    progress(float(value), str(item.get('phase','analysis'))[:40])
            except (ValueError,TypeError,AttributeError):continue
    readers=[threading.Thread(target=stdout_reader,daemon=True),threading.Thread(target=stderr_reader,daemon=True)]
    for reader in readers:reader.start()
    deadline=time.monotonic()+min(1800,max(1,float(settings.get('timeout_seconds',300))))
    try:
        child.stdin.write(encoded);child.stdin.close()
        while child.poll() is None:
            if cancel.wait(.05):raise InterruptedError('Analysis cancelled.')
            if overflow.is_set():raise ValueError('Combat runtime output exceeds its resource limit.')
            if time.monotonic()>deadline:raise TimeoutError('Combat runtime timed out; shorten the window or select a faster quality setting.')
        for reader in readers:reader.join(timeout=1)
        if cancel.is_set():raise InterruptedError('Analysis cancelled.')
        if overflow.is_set():raise ValueError('Combat runtime output exceeds its resource limit.')
        if child.returncode:raise ValueError('Optional combat runtime failed. Check its installed dependencies and model configuration.')
        def invalid_constant(value):raise ValueError('Nonfinite number in combat protocol.')
        try:response=json.loads(output.decode('utf8'),parse_constant=invalid_constant)
        except (ValueError,UnicodeError) as exc:raise ValueError('Combat runtime returned invalid JSON output.') from exc
        if not isinstance(response,dict) or response.get('protocol')!=1 or not isinstance(response.get('ok'),bool):raise ValueError('Unsupported combat runtime protocol.')
        if not response['ok']:
            error=response.get('error',{})
            raise ValueError(str(error.get('message','Combat runtime could not analyze this source.'))[:1000])
        if not isinstance(response.get('result'),dict):raise ValueError('Combat runtime result must be an object.')
        return response['result']
    finally:
        terminate_owned_process(child)
        for reader in readers:reader.join(timeout=1)
        for pipe in (child.stdout,child.stderr):pipe.close()
        if not child.stdin.closed:child.stdin.close()


def capabilities(settings, *, engine_path=None):
    from .combat_tracking import capabilities as template_capabilities
    result=template_capabilities()
    result['backend']=settings.get('backend','opencv_template')
    result['sam2']={'available':False,'reason':'Optional runtime/model has not been provisioned. No automatic download is performed.'}
    try:
        probe=run_analysis(settings, {'operation':'probe'}, threading.Event(), engine_path=engine_path)
        available=probe.get('sam2_available') is True
        if settings.get('device')=='cuda' and probe.get('cuda_available') is not True:available=False
        result['sam2']={**probe,'available':available,'reason':'' if available else 'The runtime probe did not verify SAM2 and the requested device.'}
        if available:
            result.update(automatic_target_selection=True,automatic_action_anchors=True,automatic_victim_association=True)
        result['killfeed_ocr']={'available':probe.get('rapidocr_available') is True and settings.get('killfeed_calibrated') is True,
                               'reason':'Calibrated ROI and player aliases are required for supported identity.'}
    except (OSError,ValueError,TimeoutError) as exc:result['sam2']['reason']=str(exc)
    result['available']=True if result['backend']=='opencv_template' else result['sam2']['available']
    return result


class SetupCoordinator:
    """One explicit optional installer, isolated from normal scan scheduling."""
    def __init__(self,settings):
        self.settings=settings;self.lock=threading.RLock();self.cancellation=threading.Event()
        self.current={'state':'idle','progress':0,'phase':'','error':''}
        self.closed=False

    def status(self):
        with self.lock:return dict(self.current)

    def start(self):
        with self.lock:
            if self.closed:raise ValueError('Combat setup is shutting down.')
            if self.current['state'] in ('running','verifying'):raise ValueError('Optional runtime setup is already running.')
            self.cancellation=threading.Event();self.current={'state':'running','progress':0,'phase':'Preparing optional runtime','error':''}
            threading.Thread(target=self._run,args=(self.cancellation,),name='combat-setup',daemon=True).start()
            return dict(self.current)

    def cancel(self):
        with self.lock:
            self.cancellation.set()
            return dict(self.current)

    def close(self):
        with self.lock:self.closed=True;self.cancellation.set()

    def _run(self,cancel):
        def progress(value,phase):
            with self.lock:self.current.update(progress=value,phase=phase)
        try:
            assets=self._install(cancel,progress)
            if cancel.is_set():raise InterruptedError('Optional setup cancelled.')
            if not isinstance(assets,dict) or set(assets)-{'runtime_python','model_path','model_config'}:raise ValueError('Installer returned invalid runtime assets.')
            candidate={**self.settings(),**assets}
            with self.lock:self.current.update(state='verifying',phase='Verifying runtime and model',progress=.99)
            probe=run_analysis(candidate,{'operation':'probe'},cancel)
            if probe.get('sam2_available') is not True:raise ValueError('Installed runtime/model did not pass the SAM2 capability probe.')
            with self.lock:
                if cancel.is_set():raise InterruptedError('Optional setup cancelled.')
                self.settings(assets)
                self.current.update(state='completed',phase='Optional runtime ready',progress=1)
        except Exception as exc:
            with self.lock:self.current.update(state='cancelled' if cancel.is_set() or isinstance(exc,InterruptedError) else 'failed',error=str(exc)[:1000])

    def _install(self,cancel,progress):
        script=engine_script().with_name('Prepare-CombatAI.ps1')
        powershell=shutil.which('powershell.exe')
        if not script.is_file() or not powershell:raise ValueError('Optional runtime installer is unavailable. Repair the application installation.')
        process=subprocess.Popen([powershell,'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',str(script)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        output=bytearray();overflow=threading.Event()
        def stdout_reader():
            while chunk:=process.stdout.read(4096):
                if len(output)+len(chunk)>65536:overflow.set();break
                output.extend(chunk)
        def stderr_reader():
            while line:=process.stderr.readline(4097):
                if len(line)>4096:continue
                try:
                    item=json.loads(line);value=item.get('progress')
                    if isinstance(value,(int,float)) and not isinstance(value,bool) and 0<=value<=1:progress(value,str(item.get('phase','Installing'))[:100])
                except (ValueError,TypeError,AttributeError):continue
        readers=[threading.Thread(target=stdout_reader,daemon=True),threading.Thread(target=stderr_reader,daemon=True)]
        for reader in readers:reader.start()
        deadline=time.monotonic()+1800
        try:
            while process.poll() is None:
                if cancel.wait(.1):raise InterruptedError('Optional setup cancelled.')
                if overflow.is_set():raise ValueError('Optional installer exceeded its output limit.')
                if time.monotonic()>deadline:raise TimeoutError('Optional setup exceeded 30 minutes. Retry setup explicitly.')
            for reader in readers:reader.join(timeout=1)
            if overflow.is_set():raise ValueError('Optional installer exceeded its output limit.')
            if process.returncode:raise ValueError('Optional runtime installation failed. Check internet access and available disk space, then retry.')
            return json.loads(output.decode('utf8'))
        finally:
            terminate_owned_process(process)
            for reader in readers:reader.join(timeout=1)
            process.stdout.close();process.stderr.close()
