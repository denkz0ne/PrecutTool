"""Private local sidecar. stdin/stdout JSON protocol; progress only on stderr."""
from __future__ import annotations
import contextlib
import json
from pathlib import Path
import sys
import threading

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))

def progress(value,phase):
    print(json.dumps({'progress':value,'phase':phase}),file=sys.stderr,flush=True)

def eligible_shots(evidence,anchor,start,end):
    # Event timestamps can precede the observed ammo/impact frames by a few
    # source frames. Keep the anchor tolerance bounded and source-window local.
    return [shot for shot in evidence.get('shot_candidates',[]) if len(set(shot.get('cues',[])))>=2 and start<=shot['source_seconds']<=end and -0.15<=anchor-shot['source_seconds']<=1.5]

def native_frames(path,start,end,rate):
    import cv2
    import math
    cap=cv2.VideoCapture(str(path));previous=-1.;last=-1.;yielded=False;count=0
    try:
        if cap.isOpened():cap.set(cv2.CAP_PROP_POS_MSEC,start*1000)
        while cap.isOpened():
            ok,frame=cap.read()
            if not ok:break
            t=cap.get(cv2.CAP_PROP_POS_MSEC)/1000
            if not math.isfinite(t) or t<=previous:raise ValueError('Source presentation timestamps are unavailable.')
            previous=t
            if t>end:break
            if t>=start and (rate is None or last<0 or t-last>=1/rate-.00001):
                count+=1
                if count>1800:raise ValueError('Source window exceeds the 1800-frame analysis limit.')
                last=t;yielded=True;yield t,frame
    finally:cap.release()
    if not yielded:
        from bf_highlight.review.combat_decode import ffmpeg_frames
        yield from ffmpeg_frames(path,start,end,rate)

def execute(request):
    import torch
    import sam2
    from sam2.build_sam import build_sam2_video_predictor
    settings=request['settings'];device=settings.get('device','auto')
    if request['operation']=='probe':
        # Loading the model verifies config, weights and device, rather than paths.
        resolved='cuda' if device=='auto' and torch.cuda.is_available() else ('cpu' if device=='auto' else device)
        model=build_sam2_video_predictor(settings['model_config'],settings['model_path'],device=resolved,apply_postprocessing=False)
        # A model load is insufficient: embedded runtimes also need stdlib
        # source for torchvision/JIT, and the requested GPU kernels must execute.
        import numpy as np
        from sam2.sam2_image_predictor import SAM2ImagePredictor
        with torch.inference_mode():
            image=SAM2ImagePredictor(model);image.set_image(np.zeros((64,64,3),np.uint8))
            masks,_,_=image.predict(point_coords=np.array([[32,32]],np.float32),point_labels=np.array([1]),multimask_output=True)
            if masks.shape[1:]!=(64,64):raise ValueError('SAM2 inference probe did not return source-sized masks.')
        try:
            import rapidocr_onnxruntime
            ocr=True
        except ImportError:ocr=False
        return {'sam2_available':True,'torch_version':torch.__version__,'sam2_version':getattr(sam2,'__version__','2.1'),'cuda_available':torch.cuda.is_available(),'device':resolved,'rapidocr_available':ocr}
    from bf_highlight.review.combat_sam2 import track_sam2,associate_actions,cache_bytes,_iou
    from bf_highlight.review.combat_evidence import analyse_evidence,fuse_target_evidence,analyze_target_actions
    import cv2
    path=Path(request['source_path'])
    if not path.is_file():raise ValueError('Source must be an existing local media file.')
    anchor=float(request['anchor_seconds']);video=request['video']
    start=max(0,anchor-settings['lookback_seconds']);end=min(video['duration'],anchor+settings['post_anchor_seconds'])
    rate={'fast':8,'balanced':12,'detailed':24}[settings['quality']]
    import math
    estimated=math.ceil((end-start)*rate)*(16*1024*1024+640*round(640*video['height']/video['width'])*3)
    if estimated>settings['cache_budget_mb']*1024*1024:raise ValueError('Configured SAM2 cache is too small for this quality/window. Use the 512 MB short-window preset, fast quality or a shorter window.')
    progress(.05,'evidence')
    evidence_settings={**settings,'player_aliases':list(set(settings.get('player_aliases',[])+[settings.get('player_name','')]))}
    if not settings.get('killfeed_calibrated'):evidence_settings['player_aliases']=[]
    def evidence_frames():
        last_progress=-1.
        for t,frame in native_frames(path,start,end,None):
            if t-last_progress>=.25:
                progress(.05+.23*(t-start)/max(.001,end-start),'evidence');last_progress=t
            yield t,frame
    evidence=analyse_evidence(evidence_frames(),evidence_settings)
    progress(.30,'decode');frames=[];used=0
    for t,frame in native_frames(path,start,end,rate):
        width=min(640,frame.shape[1]);small=cv2.resize(frame,(width,round(frame.shape[0]*width/frame.shape[1])),interpolation=cv2.INTER_AREA)
        used+=small.nbytes+16*1024*1024
        if used>settings['cache_budget_mb']*1024*1024:raise ValueError('SAM2 frame/state cache exceeds the configured budget. Select fast quality, shorten the window or increase the cache budget (512 MB is suggested for a short balanced window).')
        frames.append((t,small))
    if len(frames)<3:raise ValueError('Insufficient decoded source frames in the analysis window.')
    sx=video['width']/frames[0][1].shape[1];sy=video['height']/frames[0][1].shape[0]
    seed=request.get('seed')
    if seed:seed={**seed,'box':[v/s for v,s in zip(seed['box'],[sx,sy,sx,sy])]}
    if not seed:
        shots=eligible_shots(evidence,anchor,start,end)
        if shots:
            latest=max(shots,key=lambda s:s['source_seconds'])
            t=latest.get('hit_marker_seconds')
            if t is not None and abs(t-latest['source_seconds'])<=.15 and start<=t<=end:
                # A calibrated hit flash can coincide with a scope change.
                # Sample that observed frame directly, then require the normal
                # reverse/forward track before associating any source action.
                settings={**settings,'candidate_seconds':t,'candidate_is_hitmarker':True}
                # The sparse SAM2 window may not contain the exact hit-marker
                # presentation timestamp. Add the decoded source frame so the
                # candidate mask and later dense refinement share real pixels.
                exact=list(native_frames(path,max(start,t-.04),min(end,t+.04),None))
                if exact:
                    et,ef=min(exact,key=lambda item:abs(item[0]-t))
                    if all(abs(old-et)>.0005 for old,_ in frames):
                        small=cv2.resize(ef,(frames[0][1].shape[1],frames[0][1].shape[0]),interpolation=cv2.INTER_AREA)
                        frames.append((et,small));frames.sort(key=lambda item:item[0])
            else:
                settings={**settings,'candidate_seconds':max(start,latest['source_seconds']-.05)}
    resolved='cuda' if settings.get('device')=='auto' and torch.cuda.is_available() else ('cpu' if settings.get('device')=='auto' else settings['device'])
    progress(.36,'load_model')
    predictor=build_sam2_video_predictor(settings['model_config'],settings['model_path'],device=resolved,apply_postprocessing=False)
    progress(.42,'track')
    def tracking_progress(value, phase):
        progress(.42 + .30 * (value - .4) / .45, phase)
    result,masks=track_sam2(frames,settings,anchor,seed,tracking_progress,predictor)
    times=[t for t,_ in frames]
    # Refine around independently observed actions at original source rate.
    # Each bounded pass releases SAM2 state before the next; no sparse timestamp
    # is substituted for a precise shot or appearance boundary.
    refinements=[];dense_actions=[]
    support={sample['time_seconds']:(sample,frames[times.index(sample['time_seconds'])][1],masks[times.index(sample['time_seconds'])]) for sample in result['track']}
    refined_support={}
    anchors=[s['source_seconds'] for s in evidence['shot_candidates'] if len(set(s.get('cues',[])))>=2]
    anchors.extend(hit['source_seconds'] for hit in evidence.get('damage_candidates',[]))
    # Follow a verified hit briefly to observe a possible terminal animation.
    # These are sampling windows, never inferred action timestamps.
    anchors.extend(hit['source_seconds']+offset for hit in evidence.get('damage_candidates',[]) for offset in (.15,.30) if hit['source_seconds']+offset<end)
    if result.get('first_visible_seconds') is not None:anchors.append(result['first_visible_seconds'])
    refinement_anchors = sorted(set(anchors))[:12]
    for index, action_time in enumerate(refinement_anchors):
        refinement_start = .73 + .21 * index / len(refinement_anchors)
        if not result['track']:break
        near=min((item[0] for item in support.values()),key=lambda item:abs(item['time_seconds']-action_time))
        if abs(near['time_seconds']-action_time)>.15:continue
        progress(refinement_start,'refine')
        dense=[]
        dense_start=max(start,min(action_time-.10,near['time_seconds']-.02));dense_end=min(end,max(action_time+.10,near['time_seconds']+.02))
        for t,f in native_frames(path,dense_start,dense_end,None):
            small=cv2.resize(f,(frames[0][1].shape[1],frames[0][1].shape[0]),interpolation=cv2.INTER_AREA)
            dense.append((t,small))
            if cache_bytes(dense)+sum(f.nbytes for _,f in frames)+sum(f.nbytes+m.nbytes for _,f,m in refined_support.values())>settings['cache_budget_mb']*1024*1024:raise ValueError('Dense source-frame refinement exceeds the configured cache budget.')
        if len(dense)<3:continue
        shared=min(range(len(dense)),key=lambda i:abs(dense[i][0]-near['time_seconds']))
        if abs(dense[shared][0]-near['time_seconds'])>.0005:continue
        # Carry the verified object mask across the identical source frame.
        # A rectangular re-prompt can switch to the cover behind a partial head.
        seed_mask=support[near['time_seconds']][2]
        def refinement_progress(value, _phase):
            progress(refinement_start + (.21 / len(refinement_anchors)) * (value - .4) / .45, 'refine')
        refined,dm=track_sam2(dense,settings,anchor,{'time_seconds':near['time_seconds'],'box':near['box'],'confirmed':False},refinement_progress,predictor,seed_mask=seed_mask)
        if not refined['forward_agreement'] or _iou(dm[shared],seed_mask)<settings['minimum_track_confidence']:continue
        dense_times=[t for t,_ in dense]
        for sample in refined['track']:
            index=dense_times.index(sample['time_seconds'])
            item=(sample,dense[index][1],dm[index])
            support[sample['time_seconds']]=item;refined_support[sample['time_seconds']]=item
        associate_actions(evidence,[t for t,_ in dense],dm,True)
        dense_actions.append(analyze_target_actions(dense,dm,evidence,settings))
        refinements.append({'start_seconds':dense[0][0],'end_seconds':dense[-1][0],'samples':len(dense),'source_rate':True})
        if refined.get('first_visible_seconds') is not None:
            result.update({k:refined[k] for k in ('first_visible_seconds','visibility_transition_confirmed','visibility_uncertainty_seconds','visibility_reason')})
    # Automatic association needs independent action evidence and stable target.
    progress(.95,'verify')
    associated=[s for s in evidence['shot_candidates'] if s.get('association')=='crosshair_target']
    result.update(analyze_target_actions(frames,masks,evidence,settings))
    if refined_support:
        ordered=sorted(refined_support.items())
        dense_actions.append(analyze_target_actions([(t,item[1]) for t,item in ordered],[item[2] for _,item in ordered],evidence,settings))
        result['track']=[item[0] for _,item in sorted(support.items())]
    for observed in dense_actions:
        if observed.get('object_terminal_evidence'):result['object_terminal_evidence']=observed['object_terminal_evidence']
    # Owner-feed/terminal corroboration establishes automatic victim association;
    # a centered character and ammunition change alone do not identify a victim.
    result['target_association_confident']=bool(result['target_association_confident'] or (result['forward_agreement'] and associated and result.get('object_terminal_evidence')))
    result.update(fuse_target_evidence(result,evidence,anchor,settings))
    for sample in result['track']:sample['box']=[v*s for v,s in zip(sample['box'],[sx,sy,sx,sy])]
    if result.get('seed',{}).get('box'):result['seed']['box']=[v*s for v,s in zip(result['seed']['box'],[sx,sy,sx,sy])]
    result.update(hud_notification_seconds=anchor,decoded_frames=len(frames),analysis_backend='sam2')
    result['refinements']=refinements
    result['unavailable']+=result.pop('uncertainty',[])
    progress(1,'complete');return result

def main():
    try:
        raw=sys.stdin.buffer.read(1024*1024+1)
        if len(raw)>1024*1024:raise ValueError('Request exceeds protocol limit.')
        request=json.loads(raw)
        if request.get('protocol')!=1 or request.get('operation') not in ('probe','analyze'):raise ValueError('Unsupported combat protocol operation.')
        with contextlib.redirect_stdout(sys.stderr):result=execute(request)
        response={'protocol':1,'ok':True,'result':result}
    except Exception as exc:
        response={'protocol':1,'ok':False,'error':{'code':type(exc).__name__,'message':str(exc)[:1000]}}
    print(json.dumps(response,allow_nan=False),flush=True)

if __name__=='__main__':main()
