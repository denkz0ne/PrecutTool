"""Bounded GPU fallback with decoded source PTS, never nominal FPS timestamps.

The verified AV1 fallback uses NVIDIA CUVID. Missing hardware/unsupported codecs
fail explicitly; no source is rewritten and no approximate timestamps are used.
"""
from pathlib import Path
import json
import math
import queue
import re
import subprocess
import threading
import time
import numpy as np


def presentation_time(line,*,time_base=None):
    match=re.search(r'\bpts_time:([^\s]+)',line)
    if match is None:return None
    value=float(match[1])
    if not math.isfinite(value):raise ValueError('Decoder source presentation timestamp is invalid.')
    if time_base is not None:
        integer=re.search(r'\bpts:\s*(-?\d+)\b',line)
        if integer is None:raise ValueError('Decoder integer presentation timestamp is unavailable.')
        numerator,denominator=time_base
        if numerator<=0 or denominator<=0:raise ValueError('Decoder time base is invalid.')
        value=int(integer[1])*numerator/denominator
    return value


def find_ffmpeg():
    for ancestor in Path(__file__).resolve().parents:
        for relative in ('ffmpeg/ffmpeg.exe','dist/ffmpeg/ffmpeg.exe'):
            candidate=ancestor/relative
            if candidate.is_file():return candidate
    raise ValueError('Bundled FFmpeg is unavailable; repair the application installation.')


def ffmpeg_frames(path,start,end,rate,*,ffmpeg_path=None,hardware='av1_cuvid',cancel=None,timeout=120):
    cancel=cancel or threading.Event()
    if cancel.is_set():raise InterruptedError('Source decoding cancelled.')
    if not all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) for v in (start,end,timeout)) or not 0<=start<end or end-start>13.01 or (rate is not None and (isinstance(rate,bool) or not isinstance(rate,(int,float)) or not math.isfinite(rate) or not 0<rate<=240)) or not 0<timeout<=1800:
        raise ValueError('Invalid bounded source decoding window/rate.')
    if hardware not in (None,'av1_cuvid'):raise ValueError('Unsupported optional hardware decoder.')
    binary=Path(ffmpeg_path) if ffmpeg_path else find_ffmpeg()
    probe=binary.with_name('ffprobe.exe' if binary.suffix.lower()=='.exe' else 'ffprobe')
    flags=getattr(subprocess,'CREATE_NO_WINDOW',0)
    try:
        meta=subprocess.run([str(probe),'-v','error','-select_streams','v:0','-show_entries','stream=width,height','-of','json',str(path)],capture_output=True,timeout=min(timeout,10),creationflags=flags)
        if meta.returncode or len(meta.stdout)>65536:raise ValueError('Source metadata could not be read.')
        stream=json.loads(meta.stdout)['streams'][0];width,height=int(stream['width']),int(stream['height'])
    except (OSError,ValueError,KeyError,IndexError,subprocess.TimeoutExpired) as exc:
        raise ValueError('Source metadata could not be read by bundled FFmpeg.') from exc
    frame_bytes=width*height*3
    if width<=0 or height<=0 or frame_bytes>64*1024*1024:raise ValueError('Source frame exceeds decoder memory bounds.')
    command=[str(binary),'-hide_banner','-nostdin','-copyts']
    if hardware:command+=['-hwaccel','cuda','-c:v',hardware]
    command+=['-ss',str(start),'-i',str(path),'-to',str(end),'-vf',f'trim=start={start}:end={end},format=bgr24,showinfo','-an','-sn','-dn','-fps_mode','passthrough','-pix_fmt','bgr24','-f','rawvideo','pipe:1']
    process=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=flags)
    stamps=queue.Queue(maxsize=8);finished=threading.Event();errors=[];deadline=time.monotonic()+timeout
    def read_stamps():
        try:
            time_base=None
            while line:=process.stderr.readline(8193):
                if len(line)>8192:continue
                decoded=line.decode('utf8',errors='replace')
                base=re.search(r'config in time_base:\s*(\d+)/(\d+)',decoded)
                if base:time_base=(int(base[1]),int(base[2]))
                stamp=presentation_time(decoded,time_base=time_base)
                if stamp is not None:
                    if time_base is None:raise ValueError('Decoder source time base is unavailable.')
                    while not finished.is_set():
                        try:stamps.put(stamp,timeout=.05);break
                        except queue.Full:continue
        except Exception as exc:errors.append(exc)
    def watch():
        while not finished.wait(.05):
            if cancel.is_set() or time.monotonic()>deadline:
                if process.poll() is None:process.terminate()
                break
    reader=threading.Thread(target=read_stamps,daemon=True);watcher=threading.Thread(target=watch,daemon=True)
    reader.start();watcher.start();previous=-1.;last=-1.
    try:
        while True:
            payload=process.stdout.read(frame_bytes)
            if cancel.is_set():raise InterruptedError('Source decoding cancelled.')
            if time.monotonic()>deadline:raise TimeoutError('Bounded source decoding timed out.')
            if not payload:break
            if len(payload)!=frame_bytes:raise ValueError('Decoder returned an incomplete source frame.')
            while True:
                if errors:raise ValueError('Decoder source timestamps are invalid.') from errors[0]
                try:stamp=stamps.get(timeout=.05);break
                except queue.Empty:
                    if not reader.is_alive():raise ValueError('Decoder returned a frame without a source timestamp.')
                    if cancel.is_set():raise InterruptedError('Source decoding cancelled.')
                    if time.monotonic()>deadline:raise TimeoutError('Decoder source timestamps were unavailable.')
            if stamp<=previous:raise ValueError('Decoder source timestamps must increase.')
            previous=stamp
            if stamp<start or stamp>=end:continue
            if rate is None or last<0 or stamp-last>=1/rate-.00001:
                last=stamp
                yield stamp,np.frombuffer(payload,dtype=np.uint8).reshape(height,width,3).copy()
        if process.wait(timeout=2):raise ValueError('Optional AV1 GPU decoder failed; compatible NVIDIA hardware/driver is required.')
        if previous<0:raise ValueError('Optional decoder returned no source frames.')
        if errors:raise ValueError('Decoder source timestamps are invalid.') from errors[0]
    finally:
        finished.set()
        if process.poll() is None:
            process.terminate()
            try:process.wait(timeout=2)
            except subprocess.TimeoutExpired:process.kill();process.wait(timeout=2)
        reader.join(timeout=1);watcher.join(timeout=1)
        process.stdout.close();process.stderr.close()
