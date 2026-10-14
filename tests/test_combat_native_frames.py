import importlib.util
from pathlib import Path
import cv2
import numpy as np
import pytest


def engine():
    spec=importlib.util.spec_from_file_location('combat_native_test_engine',Path(__file__).resolve().parents[1]/'scripts/combat_ai_engine.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def test_native_decode_keeps_jittered_120fps_frames_and_exact_shared_timestamps(monkeypatch):
    times=[0,.0082,.0167,.0248,.0334,.0415]
    class Capture:
        def __init__(self,*args):self.i=-1
        def isOpened(self):return True
        def set(self,*args):pass
        def get(self,*args):return times[self.i]*1000
        def read(self):
            self.i+=1
            return (True,np.zeros((8,8,3),np.uint8)) if self.i<len(times) else (False,None)
        def release(self):pass
    monkeypatch.setattr(cv2,'VideoCapture',Capture)
    decoded=list(engine().native_frames('synthetic',0,.05,None))
    assert [t for t,_ in decoded]==pytest.approx(times)
    # A later refinement must contain the very same original source frame.
    refined=list(engine().native_frames('synthetic',.016,.04,None))
    assert [t for t,_ in refined]==pytest.approx(times[2:5])
