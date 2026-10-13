"""Bounded local tracking prototype. A track is evidence, never victim identity."""
from __future__ import annotations
import re
import threading
import cv2
import numpy as np


def capabilities():
    return {'backend':'opencv_template','available':True,'status':'prototype_manual_seed',
            'opencv_version':cv2.__version__, 'csrt':{'available':hasattr(cv2,'TrackerCSRT_create'),'validated':False},
            'sam2':{'available':False,'reason':'Model assets and deployment have not been provisioned or validated. No download is performed.'},
            'automatic_target_selection':False,'automatic_action_anchors':False,'automatic_victim_association':False,
            'killfeed_ocr':{'available':False,'reason':'BlockFront killfeed region and OCR accuracy are not calibrated.'},
            'limits':'Template tracking is validated on synthetic translation only; BlockFront accuracy remains unverified.'}


def decode_window(path,start,end,cancel,budget_mb=128):
    capture=cv2.VideoCapture(str(path))
    if not capture.isOpened():raise ValueError('Source video cannot be decoded.')
    frames=[]; used=0; previous=-1.0
    try:
        capture.set(cv2.CAP_PROP_POS_MSEC,start*1000)
        while True:
            if cancel.is_set():raise InterruptedError('Analysis cancelled.')
            ok,frame=capture.read()
            if not ok:break
            timestamp=capture.get(cv2.CAP_PROP_POS_MSEC)/1000.0
            if not np.isfinite(timestamp) or timestamp<=previous:
                raise ValueError('Decoder did not provide increasing source timestamps; precise timing is unavailable.')
            previous=timestamp
            if timestamp>end:break
            if timestamp<start:continue
            # Bound spatial cache while retaining every presentation timestamp.
            if frame.shape[1]>480:
                frame=cv2.resize(frame,(480,max(1,round(frame.shape[0]*480/frame.shape[1]))),interpolation=cv2.INTER_AREA)
            # Budget exhaustion abstains instead of dropping source frames.
            used+=frame.nbytes
            if used>budget_mb*1024*1024 or len(frames)>=1800:
                raise ValueError('Window exceeds the local frame cache budget. Shorten the analysis window or increase cache budget.')
            frames.append((timestamp,frame))
    finally:capture.release()
    if not frames:raise ValueError('No source frames in the requested window.')
    return frames


def _locate(frame,template,box,threshold):
    x,y,w,h=map(int,box); fh,fw=frame.shape[:2]
    radius=max(24,int(max(w,h)*1.5))
    lx=max(0,x-radius); ly=max(0,y-radius); rx=min(fw,x+w+radius); ry=min(fh,y+h+radius)
    region=frame[ly:ry,lx:rx]
    if region.shape[0]<h or region.shape[1]<w:return None
    scores=cv2.matchTemplate(region,template,cv2.TM_CCOEFF_NORMED)
    _,score,_,location=cv2.minMaxLoc(scores)
    if not np.isfinite(score) or score<threshold:return None
    # Similar candidates are ambiguous; suppress neighborhood of the best location.
    alternate=scores.copy(); px,py=location
    alternate[max(0,py-h//2):py+h//2+1,max(0,px-w//2):px+w//2+1]=-1
    if alternate.size and float(alternate.max())>=score-.04:return None
    return [lx+px,ly+py,w,h],float(score)


def track_frames(frames,seed,threshold,cancel):
    index=min(range(len(frames)),key=lambda i:abs(frames[i][0]-seed['time_seconds']))
    x,y,w,h=map(int,seed['box']); frame=frames[index][1]
    if w<4 or h<4 or x<0 or y<0 or x+w>frame.shape[1] or y+h>frame.shape[0]:
        raise ValueError('Seed box must fit inside the source frame and be at least 4 pixels wide/high.')
    template=frame[y:y+h,x:x+w].copy()
    if float(template.std())<4:raise ValueError('Seed has insufficient texture for this tracker; choose a clear target.')
    track=[{'time_seconds':frames[index][0],'box':[x,y,w,h],'confidence':1.0}]
    box=[x,y,w,h]; lost=False
    for i in range(index-1,-1,-1):
        if cancel.is_set():raise InterruptedError('Analysis cancelled.')
        match=_locate(frames[i][1],template,box,threshold)
        if match is None:lost=True;break
        box,score=match; track.append({'time_seconds':frames[i][0],'box':box,'confidence':round(score,4)})
    track.reverse()
    # Re-run chronological matching from the observed beginning and require agreement.
    box=track[0]['box']; valid=True
    by_time={t:f for t,f in frames}
    for sample in track[1:]:
        if cancel.is_set():raise InterruptedError('Analysis cancelled.')
        match=_locate(by_time[sample['time_seconds']],template,box,threshold)
        if match is None or max(abs(a-b) for a,b in zip(match[0],sample['box']))>3:valid=False;break
        box=match[0]
    return {'track':track if valid else [],'seed_confirmed':bool(seed.get('confirmed',False)),
            'forward_agreement':valid,'first_visible_seconds':None,'left_censored':not lost and valid,
            'observed_start_seconds':track[0]['time_seconds'] if valid else None,
            'visibility_reason':'tracking_lost_or_occluded' if lost else ('window_boundary_first_appearance_unknown' if valid else 'forward_validation_failed'),
            'victim_name':None,'victim_association':'unassigned','metrics':{},
            'unavailable':['First appearance cannot be established from tracker loss or a window boundary.', 'Shot, aim and lethal-hit anchors need manual evidence.', 'Victim identity requires manual confirmation; a centered object or feed row alone is insufficient.']}


def parse_feed_row(text,confidence,time_seconds,player_names):
    """Strict English role parser for already observed text, not an OCR claim."""
    result={'raw_text':text,'confidence':confidence,'time_seconds':time_seconds,'role':'unknown','killer_candidate':None,'victim_candidate':None,'owner_kill':False,'association':'unassigned'}
    match=re.fullmatch(r'\s*(\S+)\s+(killed|assisted)\s+(\S+)\s*',text,re.I)
    if match:
        killer,verb,victim=match.groups()
        role='assist' if verb.lower()=='assisted' else ('bot' if victim.lower().startswith('bot') else 'kill')
        result.update(role=role,killer_candidate=killer,victim_candidate=victim,owner_kill=role=='kill' and killer.casefold() in {n.casefold() for n in player_names})
    return result
