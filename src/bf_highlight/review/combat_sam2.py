"""Optional SAM2 evidence, with conservative bidirectional/visibility gates.

Scores qualify mask agreement, not calibrated enemy identity probabilities.
An absent mask is never itself a first appearance or a lethal hit.
"""
from __future__ import annotations
from contextlib import nullcontext
from pathlib import Path
import tempfile
import cv2
import numpy as np


def mask_box(mask):
    mask=np.asarray(mask,dtype=bool).squeeze()
    if mask.ndim!=2:return None
    y,x=np.nonzero(mask);h,w=mask.shape
    if len(x)<8 or len(x)>h*w*.20:return None
    box=[int(x.min()),int(y.min()),int(np.ptp(x)+1),int(np.ptp(y)+1)]
    if box[2]>w*.5 or box[3]>h*.7 or box[3]<3:return None
    # HUD panels and the player's own weapon cannot establish an enemy target.
    if box[1]+box[3]/2<h*.20 or box[1]+box[3]/2>h*.82:return None
    return box


def _iou(a,b):
    union=np.count_nonzero(a|b)
    return np.count_nonzero(a&b)/union if union else 0.


def cache_bytes(frames):
    # SAM2 retains 1024x1024 RGB float frames even when offloaded to CPU.
    # Reserve another 4 MiB/frame for masks/state/features, not just small BGR.
    return sum(f.nbytes+16*1024*1024 for _,f in frames)


def verify_edge_entry(frames,masks,first,predictor,threshold):
    """Independent image segmentation and observed inward motion corroboration.

    Deliberately supports only visible image-edge entry. Interior occlusion,
    scope transitions and failed image confirmation stay unknown.
    """
    if first<2 or first+2>=len(frames):return False
    boxes=[mask_box(masks[i]) for i in range(first,first+3)]
    if any(b is None for b in boxes):return False
    h,w=masks[first].shape;left=boxes[0][0]<=2;right=boxes[0][0]+boxes[0][2]>=w-2
    if not (left or right):return False
    centers=[b[0]+b[2]/2 for b in boxes]
    if left and not centers[0]<centers[1]<centers[2]:return False
    if right and not centers[0]>centers[1]>centers[2]:return False
    from sam2.sam2_image_predictor import SAM2ImagePredictor
    image=SAM2ImagePredictor(predictor)
    for i in range(first-2,first+2):
        image.set_image(cv2.cvtColor(frames[i][1],cv2.COLOR_BGR2RGB))
        b=boxes[min(max(i-first,0),2)];point=[max(1,min(w-2,b[0]+b[2]/2)),b[1]+b[3]/2]
        candidates,scores,_=image.predict(point_coords=np.array([point],np.float32),point_labels=np.array([1]),multimask_output=True)
        matching=[score for m,score in zip(candidates,scores) if mask_box(m) and _iou(m.astype(bool),masks[max(i,first)])>.65]
        if i<first and matching and max(matching)>.30:return False
        if i>=first and (not matching or max(matching)<threshold):return False
    return True


def assess_track(times,reverse_masks,forward_masks,seed_index,manual=False,threshold=.75,entry_verified=False):
    track=[];agreements=[];present=[]
    for i,(t,a,b) in enumerate(zip(times,reverse_masks,forward_masks)):
        box=mask_box(a);score=_iou(a,b) if box else 0
        present.append(box is not None and score>=threshold)
        if present[-1]:
            track.append({'time_seconds':float(t),'box':box,'confidence':float(score)})
            agreements.append(score)
    valid=bool(len(track)>=2 and present[seed_index] and np.mean(agreements)>=threshold)
    # Never stitch a later reacquired mask onto the original identity.
    if valid:
        lo=seed_index;hi=seed_index
        while lo>0 and present[lo-1]:lo-=1
        while hi+1<len(present) and present[hi+1]:hi+=1
        track=[sample for sample in track if times[lo]<=sample['time_seconds']<=times[hi]]
        valid=len(track)>=2
    result={'track':track if valid else [],'forward_agreement':valid,
            'target_association_confident':bool(valid and manual),'first_visible_seconds':None,
            'visibility_transition_confirmed':False,'visibility_uncertainty_seconds':None,
            'left_censored':bool(valid and track[0]['time_seconds']==times[0]),'visibility_reason':'loss_or_occlusion_not_appearance',
            'unavailable':[],'metrics':{},'victim_name':None,'victim_association':'unassigned'}
    if valid:
        first=times.index(track[0]['time_seconds'])
        # Positive visible entry from image boundary; interior loss can be occlusion
        # or segmentation failure, and therefore requires manual review.
        box=mask_box(reverse_masks[first]);h,w=reverse_masks[first].shape
        edge=box[0]<=2 or box[0]+box[2]>=w-2
        persistent=all(present[first:min(len(present),first+3)]) and len(present)-first>=3
        if first>0 and edge and persistent and not any(present[:first]) and entry_verified:
            result.update(first_visible_seconds=float(times[first]),visibility_transition_confirmed=True,
                          visibility_uncertainty_seconds=float(times[first]-times[first-1]),
                          visibility_reason='bidirectional_visible_image_edge_entry')
        elif first==0:result['visibility_reason']='window_boundary_first_appearance_unknown'
    if not valid:result['unavailable'].append('Target segmentation did not agree in both temporal directions.')
    if result['first_visible_seconds'] is None:result['unavailable'].append('First appearance remains unknown: loss, occlusion or window boundary.')
    return result


def verified_masks(times, masks, result):
    """Only the contiguous bidirectionally verified identity can support actions."""
    supported={sample['time_seconds'] for sample in result['track']} if result['forward_agreement'] else set()
    return [mask if t in supported else np.zeros_like(mask,dtype=bool) for t,mask in zip(times,masks)]


def associate_actions(evidence,times,masks,valid):
    if not valid:return
    for shot in evidence.get('shot_candidates',[]):
        if len(set(shot.get('cues',[])))<2:continue
        interval=shot.get('source_interval',[shot['source_seconds'],shot['source_seconds']])
        if interval[1]-interval[0]>.06:continue
        indices=[i for i,t in enumerate(times) if interval[0]-.0005<=t<=interval[1]+.0005]
        if not indices or min(abs(times[i]-interval[0]) for i in indices)>.0005 or min(abs(times[i]-interval[1]) for i in indices)>.0005:continue
        for i in indices:
            mask=masks[i];h,w=mask.shape
            # The opaque reticle can punch a two-pixel hole in a valid mask.
            nearby=mask[max(0,h//2-2):h//2+3,max(0,w//2-2):w//2+3]
            if nearby.any() and mask_box(mask):
                shot.update(association='crosshair_target',association_source_seconds=float(times[i]),association_basis='target_at_source_frame_shot_bracket')
                break


def select_candidate(predictor,frame,threshold,image=None):
    """Distinct character-shaped mask hypotheses around, never on, the reticle."""
    from sam2.sam2_image_predictor import SAM2ImagePredictor
    image=image or SAM2ImagePredictor(predictor);image.set_image(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB))
    h,w=frame.shape[:2];candidates=[]
    # Later screenshots can shift a zoomed target below the canvas center.
    # Keep those prompts local to the reticle; mask geometry and independent
    # tracks still decide whether the candidate is usable.
    for dx,dy in [(0,-.04),(.015,-.025),(-.015,-.025),(.02,.025),(-.02,.025),(.04,.12)]:
        masks,scores,_=image.predict(point_coords=np.array([[w*(.5+dx),h*(.5+dy)]],np.float32),point_labels=np.array([1]),multimask_output=True)
        for mask,score in zip(masks,scores):
            box=mask_box(mask)
            if box is None or score<threshold:continue
            x,y,bw,bh=box
            # An enemy behind cover can expose only a head. A square head is
            # retained as a hypothesis; action/identity still need corroboration.
            if not .18<=bw/bh<=1.2 or bh<h*.025 or bw<4 or bw*bh>w*h*.08:continue
            vertical_limit=.22 if dy>=.10 else .15
            if abs(x+bw/2-w/2)>w*.08 or abs(y+bh/2-h/2)>h*vertical_limit:continue
            if any(_iou(mask.astype(bool),old[0])>.65 for old in candidates):continue
            candidates.append((mask.astype(bool),float(score),box))
    return candidates


def track_sam2(frames,settings,anchor,seed=None,progress=None,predictor=None,seed_mask=None):
    import torch
    from sam2.build_sam import build_sam2_video_predictor
    times=[t for t,_ in frames];height,width=frames[0][1].shape[:2]
    device=settings.get('device','auto')
    if device=='auto':device='cuda' if torch.cuda.is_available() else 'cpu'
    if device=='cuda' and not torch.cuda.is_available():raise ValueError('CUDA is unavailable in the selected runtime.')
    predictor=predictor or build_sam2_video_predictor(settings['model_config'],settings['model_path'],device=device,apply_postprocessing=False)
    with tempfile.TemporaryDirectory(prefix='precut-combat-') as folder:
        for i,(_,frame) in enumerate(frames):
            if not cv2.imwrite(str(Path(folder)/f'{i:05d}.jpg'),frame):raise ValueError('Cannot prepare bounded tracking frames.')
        autocast=torch.autocast('cuda',dtype=torch.bfloat16) if device=='cuda' else nullcontext()
        with torch.inference_mode(),autocast:
            manual=bool(seed and seed.get('confirmed'))
            seed_time=seed['time_seconds'] if seed else settings.get('candidate_seconds',max(times[0],anchor-.25))
            index=min(range(len(times)),key=lambda i:abs(times[i]-seed_time))
            if seed:
                x,y,w,h=seed['box'];prompt={'box':np.array([x,y,x+w,y+h],np.float32)}
            else:
                from sam2.sam2_image_predictor import SAM2ImagePredictor
                image=SAM2ImagePredictor(predictor);options=[];all_candidates=[]
                center=settings.get('candidate_seconds',anchor-.4)
                # A confirmed ammunition/shot cue may precede delayed HUD text
                # by more than a second. Search around that observed action.
                upper=center+.05 if 'candidate_seconds' in settings else min(anchor-.08,center+.2)
                if settings.get('candidate_is_hitmarker'):
                    nearest=min(range(len(times)),key=lambda i:abs(times[i]-center))
                    search=[nearest] if abs(times[nearest]-center)<=.07 else []
                else:
                    search=[i for i,t in enumerate(times) if max(times[0],center-.3)<=t<=upper]
                search=search[::max(1,len(search)//8)]
                competing=False
                for i in search:
                    candidates=select_candidate(predictor,frames[i][1],settings.get('minimum_candidate_score',.80),image)
                    all_candidates.extend(candidates)
                    if len(candidates)>1:competing=True
                    if len(candidates)==1:options.append((candidates[0][1],i,candidates[0]))
                # Separate singleton objects across the search interval are also
                # competing identities until the user supplies a seed.
                for _,i,a in options:
                    for _,j,b in options:
                        ac=np.array([a[2][0]+a[2][2]/2,a[2][1]+a[2][3]/2]);bc=np.array([b[2][0]+b[2][2]/2,b[2][1]+b[2][3]/2])
                        if abs(times[i]-times[j])<.25 and np.linalg.norm(ac-bc)>width*.06:competing=True
                if not options or competing:
                    result=assess_track(times,[np.zeros((height,width),bool)]*len(frames),[np.zeros((height,width),bool)]*len(frames),index)
                    result['hypotheses']=[{'box':c[2],'confidence':c[1]} for c in all_candidates[:10]]
                    result['unavailable'].append('Automatic target is ambiguous or unverified; select a target manually.')
                    return result,[np.zeros((height,width),bool)]*len(frames)
                _,index,candidate=max(options,key=lambda item:item[0]);candidates=[candidate]
            state=predictor.init_state(video_path=folder,offload_video_to_cpu=True,offload_state_to_cpu=True)
            if seed_mask is not None:
                if np.asarray(seed_mask).shape!=(height,width) or mask_box(seed_mask) is None:raise ValueError('Refinement seed mask must fit the source frame.')
                predictor.add_new_mask(state,frame_idx=index,obj_id=1,mask=np.asarray(seed_mask,dtype=bool))
            elif seed:predictor.add_new_points_or_box(state,frame_idx=index,obj_id=1,**prompt)
            else:predictor.add_new_mask(state,frame_idx=index,obj_id=1,mask=candidates[0][0])
            empty=lambda:[np.zeros((height,width),bool) for _ in frames]
            reverse=empty()
            for i,ids,logits in predictor.propagate_in_video(state,start_frame_idx=index,reverse=True):
                reverse[i]=(logits[0,0]>0).cpu().numpy()
                if progress:progress(.4+.2*(index-i)/max(1,index),'track')
            # Extend beyond seed to validate terminal observations; no identity from loss.
            for i,ids,logits in predictor.propagate_in_video(state,start_frame_idx=index):reverse[i]=(logits[0,0]>0).cpu().numpy()
            first=index
            while first>0 and mask_box(reverse[first-1]) is not None:first-=1
            predictor.reset_state(state)
            box=mask_box(reverse[first])
            if box is None:return assess_track(times,reverse,empty(),index,manual),reverse
            x,y,w,h=box
            predictor.add_new_points_or_box(state,frame_idx=first,obj_id=1,box=np.array([x,y,x+w,y+h],np.float32))
            forward=empty()
            for i,ids,logits in predictor.propagate_in_video(state,start_frame_idx=first):
                forward[i]=(logits[0,0]>0).cpu().numpy()
                if progress:progress(.65+.2*i/max(1,len(frames)-1),'track')
            result=assess_track(times,reverse,forward,index,manual,settings.get('minimum_track_confidence',.85))
            if result['forward_agreement'] and result['track']:
                first=next(i for i,t in enumerate(times) if t==result['track'][0]['time_seconds'])
                if verify_edge_entry(frames,reverse,first,predictor,settings.get('minimum_track_confidence',.85)):
                    result=assess_track(times,reverse,forward,index,manual,settings.get('minimum_track_confidence',.85),entry_verified=True)
            box=mask_box(reverse[index])
            result['seed']={'time_seconds':times[index],'box':box,'confirmed':manual,'selection_basis':'manual' if manual else 'crosshair_candidate'}
            result['tracking_resolution']=[width,height]
            result['source_timestamp_policy']='decoded_presentation_timestamps'
            return result,verified_masks(times,reverse,result)
