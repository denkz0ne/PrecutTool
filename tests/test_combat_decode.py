import threading
from pathlib import Path
import cv2
import numpy as np
import pytest
from bf_highlight.review import combat_decode


def test_showinfo_retains_presentation_time_not_nominal_fps():
    assert combat_decode.presentation_time('n: 2 pts: 123456 pts_time:3.002489 duration:0') == 3.002489
    assert combat_decode.presentation_time('configuration: time_base: 1/90000') is None
    with pytest.raises(ValueError): combat_decode.presentation_time('pts_time:nan')


def test_integer_pts_uses_source_timebase_without_showinfo_rounding():
    assert combat_decode.presentation_time('n: 2 pts: 339287 pts_time:3.76986',time_base=(1,90000)) == 339287/90000


def test_streamed_cpu_source_times_and_sample_rate(tmp_path):
    ffmpeg=Path(__file__).resolve().parents[1]/'dist/ffmpeg/ffmpeg.exe'
    if not ffmpeg.is_file():pytest.skip('Bundled development FFmpeg is unavailable')
    source=tmp_path/'generated.avi'
    writer=cv2.VideoWriter(str(source),cv2.VideoWriter_fourcc(*'MJPG'),30,(64,48))
    for i in range(30):writer.write(np.full((48,64,3),i*5,np.uint8))
    writer.release()
    samples=list(combat_decode.ffmpeg_frames(source,.2,.6,10,ffmpeg_path=ffmpeg,hardware=None))
    assert len(samples)==4
    assert samples[0][0]==pytest.approx(.2,abs=.000002)
    assert all(.2<=t<.6 for t,_ in samples)
    assert all(f.shape==(48,64,3) for _,f in samples)
    assert all(b[0]>a[0] for a,b in zip(samples,samples[1:]))


def test_cancelled_iterator_never_starts_decoder(tmp_path):
    cancel=threading.Event();cancel.set()
    with pytest.raises(InterruptedError):list(combat_decode.ffmpeg_frames(tmp_path/'missing',0,1,10,cancel=cancel))


def test_invalid_window_is_rejected_before_source_access(tmp_path):
    with pytest.raises(ValueError):list(combat_decode.ffmpeg_frames(tmp_path/'missing',1,0,10))
