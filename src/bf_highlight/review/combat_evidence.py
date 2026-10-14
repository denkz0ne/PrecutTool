"""Conservative local HUD evidence. All times remain source-video seconds.

OCR geometry and confidence are retained. Feed observations never by themselves
identify a tracked object. No illumination change alone is treated as a shot.
"""
from __future__ import annotations
import math
from collections import deque
import re
import numpy as np
import cv2


def _region(frame, region):
    h,w=frame.shape[:2]
    x,y,rw,rh=region
    return frame[int(y*h):int((y+rh)*h),int(x*w):int((x+rw)*w)],int(x*w),int(y*h)


def _tokens(reader, frame):
    result=reader(frame)
    rows=result[0] if isinstance(result,tuple) else result
    tokens=[]
    for item in rows or []:
        try:
            points=np.asarray(item[0],dtype=float)
            text=str(item[1]).strip(); score=float(item[2])
            if text and math.isfinite(score):
                tokens.append({'text':text,'confidence':score,'bbox':[float(points[:,0].min()),float(points[:,1].min()),float(np.ptp(points[:,0])),float(np.ptp(points[:,1]))]})
        except (ValueError,TypeError,IndexError):
            continue
    return tokens


def _rows(tokens):
    groups=[]
    for token in sorted(tokens,key=lambda t:(t['bbox'][1],t['bbox'][0])):
        cy=token['bbox'][1]+token['bbox'][3]/2
        group=next((g for g in groups if abs(cy-g[0]['bbox'][1]-g[0]['bbox'][3]/2)<max(4,token['bbox'][3]*.55)),None)
        if group is None: groups.append([token])
        else: group.append(token)
    return [sorted(g,key=lambda t:t['bbox'][0]) for g in groups]


def _name(value):
    return re.fullmatch(r'(?:\[BOT\]\s*)?[A-Za-z0-9_]{2,32}',value)


def _panel_tokens(crop,reader):
    gray=cv2.cvtColor(crop,cv2.COLOR_BGR2GRAY)
    _,_,stats,_=cv2.connectedComponentsWithStats((gray<50).astype(np.uint8))
    hsv=cv2.cvtColor(crop,cv2.COLOR_BGR2HSV)
    colored=(hsv[:,:,1]>60)&(hsv[:,:,2]>65)
    output=[]
    for x,y,w,h,area in stats[1:]:
        if w<120 or not 12<=h<=max(90,crop.shape[0]*.22) or w/h<4 or area/(w*h)<.4: continue
        cols=colored[y:y+h,x:x+w].sum(axis=0)>1
        runs=[];start=None
        for pos,on in enumerate(cols.tolist()+[False]):
            if on and start is None:start=pos
            if not on and start is not None:
                if pos-start>=2:runs.append([start,pos])
                start=None
        merged=[]
        for a,b in runs:
            if merged and a-merged[-1][1]<=max(5,h*.38):merged[-1][1]=b
            else:merged.append([a,b])
        named=[]
        for a,b in merged:
            if b-a<h*.6:continue
            part=crop[y:y+h,x+a:x+b]
            padded=cv2.copyMakeBorder(part,8,8,8,8,cv2.BORDER_CONSTANT)
            enlarged=cv2.resize(padded,None,fx=3,fy=3,interpolation=cv2.INTER_NEAREST)
            found=_tokens(reader,enlarged)
            text=''.join(t['text'] for t in found)
            if _name(text):named.append({'text':text,'confidence':min(t['confidence'] for t in found),'bbox':[int(x+a),int(y),int(b-a),int(h)]})
        if len(named)==1:
            name=named[0];left=max(0,name['bbox'][0]-x)
            icon=crop[y:y+h,x:x+left]
            white=(icon.min(axis=2)>170) if icon.size else np.zeros((0,0),bool)
            if x<=crop.shape[1]*.04 and left>=h*.8 and white.sum()>=max(3,h*.2):
                name['compact_owner_row']=True;output.append(name)
        elif len(named)==2:output.extend(named)
        elif len(named)==3:
            full=_tokens(reader,crop[y:y+h,x:x+w])
            if any('+' in t['text'] for t in full):
                a,b,v=named;output.extend([{'text':a['text']+' + '+b['text'],'confidence':min(a['confidence'],b['confidence']),'bbox':[a['bbox'][0],a['bbox'][1],b['bbox'][0]+b['bbox'][2]-a['bbox'][0],a['bbox'][3]]},v])
    return output


def _font_tokens(crop,settings):
    from .combat_font import load_font_atlas,font_panel_tokens
    atlas=load_font_atlas(settings['font_atlas_path'])
    gray=cv2.cvtColor(crop,cv2.COLOR_BGR2GRAY)
    _,_,stats,_=cv2.connectedComponentsWithStats((gray<50).astype(np.uint8))
    tokens=[]
    for x,y,w,h,area in stats[1:]:
        if w<120 or not 12<=h<=max(90,crop.shape[0]*.22) or w/h<4 or area/(w*h)<.4:continue
        tokens.extend(font_panel_tokens(crop[y:y+h,x:x+w],atlas,x,y,settings))
    return tokens


def _feed(frame,reader,settings):
    crop,ox,oy=_region(frame,settings.get('killfeed_roi') or settings.get('killfeed_region') or [0,.20,.25,.09])
    if not crop.size: return []
    tokens=_font_tokens(crop,settings) if settings.get('font_atlas_path') else _tokens(reader,crop)
    panels=[] if settings.get('font_atlas_path') or settings.get('killfeed_icon_gaps') else _panel_tokens(crop,reader)
    if panels: tokens=panels
    # Pixelated feed OCR sometimes joins names with the intervening weapon icon.
    # Separate colored name runs from white icons before a second OCR pass.
    if not settings.get('killfeed_icon_gaps') and not panels and not settings.get('font_atlas_path'):
        hsv=cv2.cvtColor(crop,cv2.COLOR_BGR2HSV)
        colored=(hsv[:,:,1]>70)&(hsv[:,:,2]>65)
        replacement=[]
        for group in _rows(tokens):
            y=max(0,int(min(t['bbox'][1] for t in group))-2)
            end=min(crop.shape[0],int(max(t['bbox'][1]+t['bbox'][3] for t in group))+3)
            columns=colored[y:end].sum(axis=0)>1
            runs=[]; start=None
            for x,active in enumerate(columns.tolist()+[False]):
                if active and start is None: start=x
                if not active and start is not None:
                    if x-start>=2: runs.append([start,x])
                    start=None
            merged=[]
            for a,b in runs:
                if merged and a-merged[-1][1]<=max(5,(end-y)*.28): merged[-1][1]=b
                else: merged.append([a,b])
            refined=[]
            for a,b in merged:
                if b-a<max(12,(end-y)*.8): continue
                part=crop[y:end,max(0,a-2):min(crop.shape[1],b+2)]
                found=_tokens(reader,part)
                text=''.join(t['text'] for t in found)
                if _name(text): refined.append({'text':text,'confidence':min(t['confidence'] for t in found),'bbox':[a,y,b-a,end-y]})
            # Keep the original attacker/assist text: losing a plus changes roles.
            replacement.extend(group if any('+' in t['text'] for t in group) or len(refined)!=2 else refined)
        if replacement: tokens=replacement
    observations=[]
    aliases={str(a).casefold() for a in settings.get('player_aliases',[]) if a}
    threshold=float(settings.get('ocr_min_confidence',.80))
    for group in _rows(tokens):
        names=[t for t in group if _name(t['text'])]
        text=' '.join(t['text'] for t in group)
        kind='unknown'; killer=victim=None; assists=[]; ambiguous=True;assist_unknown_count=0;font_qualified=False
        compact=bool(len(group)==1 and group[0].get('compact_owner_row'))
        if settings.get('font_atlas_path'):
            slots=[t for t in group if _name(t['text']) or t.get('unreadable_name')]
            pluses=[t for t in group if t['text']=='+']
            if len(slots)>=2:
                victim_token=slots[-1];actors=slots[:-1]
                separators=len(pluses)==len(actors)-1 and all(any(a['bbox'][0]+a['bbox'][2]<=p['bbox'][0]<b['bbox'][0] for p in pluses) for a,b in zip(actors,actors[1:]))
                gap=victim_token['bbox'][0]-actors[-1]['bbox'][0]-actors[-1]['bbox'][2]
                if separators and gap>=max(5,victim_token['bbox'][3]*.5) and victim_token.get('font_match_accepted'):
                    killer=actors[0]['text'] if actors[0].get('font_match_accepted') else None
                    assists=[t['text'] for t in actors[1:] if t.get('font_match_accepted')]
                    assist_unknown_count=sum(not t.get('font_match_accepted') for t in actors[1:])
                    victim=victim_token['text'];kind='kill';font_qualified=bool(killer or any(a.casefold() in aliases for a in assists));ambiguous=not font_qualified
        elif compact:
            victim=group[0]['text'];kind='kill';ambiguous=False
        elif len(names)==2:
            a,b=names
            gap=b['bbox'][0]-a['bbox'][0]-a['bbox'][2]
            if gap>=max(5,a['bbox'][3]*.5):
                killer=a['text']; victim=b['text']; kind='kill'; ambiguous=False
        elif len(group)==2 and '+' in group[0]['text'] and _name(group[1]['text']):
            parts=[p.strip() for p in group[0]['text'].split('+')]
            if all(_name(p) for p in parts): killer=parts[0]; assists=parts[1:]; victim=group[1]['text']; kind='kill'; ambiguous=False
        elif len(names)>=3:
            victim_token=names[-1];attackers=names[:-1]
            pluses=[t for t in group if t['text']=='+']
            if len(pluses)==len(attackers)-1 and all(any(a['bbox'][0]+a['bbox'][2]<=p['bbox'][0]<b['bbox'][0] for p in pluses) for a,b in zip(attackers,attackers[1:])) and victim_token['bbox'][0]-attackers[-1]['bbox'][0]-attackers[-1]['bbox'][2]>=max(5,victim_token['bbox'][3]*.5):
                killer=attackers[0]['text'];assists=[t['text'] for t in attackers[1:]];victim=victim_token['text'];kind='kill';ambiguous=False
        if victim and re.match(r'^\[BOT\]',victim,re.I): kind='bot'
        owner_role='killer' if killer and killer.casefold() in aliases else ('assist' if any(a.casefold() in aliases for a in assists) else 'other')
        score=min(t['confidence'] for t in group if not settings.get('font_atlas_path') or t.get('font_match_accepted')) if any(t.get('font_match_accepted') for t in group) or not settings.get('font_atlas_path') else 0.
        x=min(t['bbox'][0] for t in group); y=min(t['bbox'][1] for t in group)
        right=max(t['bbox'][0]+t['bbox'][2] for t in group); bottom=max(t['bbox'][1]+t['bbox'][3] for t in group)
        observations.append({'text':text,'confidence':score,'bbox':[x+ox,y+oy,right-x,bottom-y], 'tokens':group,'roles':{'killer':killer,'victim':victim,'assist':assists}, 'kind':kind,'owner_role':owner_role,'compact_owner_row':compact,'assist_unknown_count':assist_unknown_count,'confidence_basis':'minimum_supported_glyph_iou' if settings.get('font_atlas_path') else 'ocr_reader_score','ambiguous':ambiguous or (not (font_qualified or all(t.get('font_match_accepted') for t in group)) and score<threshold)})
    return observations


def _native_marker(frame,settings):
    region=settings.get('hit_marker_region');color=settings.get('hit_marker_color_bgr')
    if not region or color is None:return 0
    crop,_,_=_region(frame,region)
    if not crop.size:return 0
    matching=np.max(np.abs(crop.astype(float)-np.asarray(color,dtype=float)),axis=2)<=float(settings.get('hit_marker_color_tolerance',25))
    # A localized marker cannot fill the calibrated crosshair region.
    return int(matching.sum()) if matching.mean()<.6 else 0


def analyse_evidence(frames, settings, ocr_reader=None):
    result={'feed_observations':[],'owner_kill_candidates':[],'shot_candidates':[],'damage_candidates':[],'uncertainty':[]}
    if ocr_reader is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
            ocr_reader=RapidOCR(intra_op_num_threads=int(settings.get("ocr_threads",1)),inter_op_num_threads=1)
        except (ImportError,RuntimeError,OSError):
            result['uncertainty'].append('ocr_runtime_unavailable'); return result
    episodes={}; previous={}; ammo_previous=None
    local_frames=deque(maxlen=3); last_timestamp=None; last_feed_time=None; feed_sample_count=0; last_ammo_time=None; marker_previous=0; local_notice=None; previous_local_present=None
    for timestamp,frame in frames:
        if not math.isfinite(float(timestamp)) or frame is None: continue
        timestamp=float(timestamp)
        if last_timestamp is not None and timestamp<=last_timestamp:
            result['uncertainty'].append('nonmonotonic_source_frames'); continue
        last_timestamp=timestamp
        local_frames.append((timestamp,frame))
        sample_feed=last_feed_time is None or timestamp-last_feed_time+1e-8>=1/float(settings.get('feed_sample_fps',10))
        try:
            observations=_feed(frame,ocr_reader,settings) if sample_feed else []
            if sample_feed:last_feed_time=timestamp
        except (RuntimeError,ValueError,OSError,cv2.error):
            result['uncertainty'].append('ocr_frame_failed'); continue
        local_present=False
        if sample_feed and settings.get('local_kill_region'):
            local_crop,_,_=_region(frame,settings['local_kill_region'])
            local_tokens=_tokens(ocr_reader,local_crop) if local_crop.size else []
            local_present=any(t['confidence']>=float(settings.get('ocr_min_confidence',.8)) and re.search(r'(?i)\+?\s*1\s*Kill\s*(?:\(s\))?',t['text']) for t in local_tokens)
            if local_present and previous_local_present is False:local_notice=timestamp
            previous_local_present=local_present
        present={}
        if sample_feed:feed_sample_count+=1
        for observation in observations:
            if observation.get('compact_owner_row') and settings.get('owner_feed_compact') and len(settings.get('player_aliases',[]))==1 and local_notice is not None and 0<=timestamp-local_notice<=.5:
                observation['roles']['killer']=settings['player_aliases'][0]
                observation['owner_role']='killer';observation['local_kill_notice_seconds']=local_notice
            observation['source_seconds']=timestamp
            index=len(result['feed_observations']); result['feed_observations'].append(observation)
            key=(observation['roles']['killer'],observation['roles']['victim'])
            if observation['ambiguous'] or observation['kind']!='kill' or observation['owner_role']!='killer': continue
            # Persistence establishes identity, never moves a notification to the anchor.
            if key in previous and timestamp-previous[key]['last']<=float(settings.get('feed_consensus_gap_seconds',.5)):
                episode=previous[key]; episode['indices'].append(index); episode['last']=timestamp
                episode['confidence']=min(episode['confidence'],observation['confidence'])
            else:
                episode={'first':timestamp,'last':timestamp,'indices':[index],'confidence':observation['confidence'],'victim':key[1],'onset_confirmed':feed_sample_count>1,'local_notice':observation.get('local_kill_notice_seconds')}
                episodes[(key,timestamp)]=episode
            present[key]=episode
        if sample_feed:
            previous.update(present)
            previous={k:e for k,e in previous.items() if timestamp-e['last']<=float(settings.get('feed_consensus_gap_seconds',.5))}
        marker=_native_marker(frame,settings)
        if marker-marker_previous>=int(settings.get('hit_marker_min_pixels',4)):
            result['damage_candidates'].append({'source_seconds':timestamp,'cues':['calibrated_hit_marker'],'association':'unknown','confidence':None,'confidence_basis':'configured_color_match'})
        marker_previous=marker
        sample_ammo=last_ammo_time is None or timestamp-last_ammo_time+1e-8>=1/float(settings.get('ammo_sample_fps',30))
        if settings.get('ammo_region') and sample_ammo:
            last_ammo_time=timestamp
            crop,_,_=_region(frame,settings['ammo_region'])
            texts=_tokens(ocr_reader,crop) if crop.size else []
            values=[(int(m.group(1)),t['confidence']) for t in texts if (m:=re.fullmatch(r'(\d{1,3})\s*/\s*\d{1,3}',t['text']))]
            if len(values)==1 and values[0][1]>=float(settings.get('ocr_min_confidence',.8)):
                ammo=values[0][0]
                if ammo_previous and 0<ammo_previous[1]-ammo<=3 and timestamp-ammo_previous[0]<=.3:
                    result['shot_candidates'].append({'source_seconds':timestamp,'confidence':values[0][1],'cues':['ammo_decrease'],'association':'unknown','uncertainty_seconds':timestamp-ammo_previous[0],'source_interval':[ammo_previous[0],timestamp]})
                ammo_previous=(timestamp,ammo)
        # A localized warm transient must disappear in the following frame, while
        # the scene outside the calibrated weapon region stays stable. This rejects
        # scene cuts and lighting changes. It only corroborates an ammo observation.
        ordered=list(local_frames)
        if settings.get('muzzle_region') and len(ordered)==3:
            for i in (1,):
                before,current,after=ordered[i-1][1],ordered[i][1],ordered[i+1][1]
                if before.shape != current.shape or after.shape != current.shape: continue
                region,ox,oy=_region(current,settings['muzzle_region'])
                if not region.size: continue
                h,w=region.shape[:2]
                prev=before[oy:oy+h,ox:ox+w]; nxt=after[oy:oy+h,ox:ox+w]
                warm=lambda a:(a[:,:,2]>210)&(a[:,:,1]>140)&(a[:,:,0]<110)
                transient=warm(region)&~warm(prev)&~warm(nxt)
                outside=np.ones(current.shape[:2],dtype=bool); outside[oy:oy+h,ox:ox+w]=False
                background=float(np.mean(np.abs(current.astype(float)-before.astype(float))[outside])) if outside.any() else 255
                if transient.mean()<.004 or background>12: continue
                for shot in result['shot_candidates']:
                    if abs(shot['source_seconds']-ordered[i][0])<=.04:
                        shot['cues'].append('muzzle_flash')
                        shot['flash_source_seconds']=float(ordered[i][0])
                        shot['uncertainty_seconds']=max(shot['uncertainty_seconds'],float(ordered[i+1][0]-ordered[i-1][0]))
    for shot in result['shot_candidates']:
        markers=[hit for hit in result['damage_candidates'] if abs(hit['source_seconds']-shot['source_seconds'])<=.1]
        if markers:
            marker=min(markers,key=lambda h:abs(h['source_seconds']-shot['source_seconds']))
            shot['cues'].append('calibrated_hit_marker');shot['hit_marker_seconds']=marker['source_seconds']
    for episode in episodes.values():
        if len(episode['indices'])>=int(settings.get('feed_consensus_frames',2)):
            result['owner_kill_candidates'].append({'source_seconds':episode['first'],'notification_seconds':episode['first'],'victim':episode['victim'],'confidence':episode['confidence'],'observation_indices':episode['indices'],'notification_onset_confirmed':episode['onset_confirmed'],'left_censored':not episode['onset_confirmed'],'local_kill_notice_seconds':episode.get('local_notice')})
    if not settings.get('player_aliases'): result['uncertainty'].append('player_aliases_not_calibrated')
    if not result['shot_candidates']: result['uncertainty'].append('shot_evidence_unavailable')
    result['uncertainty'].append('lethal_hit_evidence_unavailable')
    if not result['damage_candidates']:result['uncertainty'].append('damage_evidence_unavailable')
    return result


def _interval_uncertainty(*bounds):
    # A difference between independently bracketed times has the sum of their
    # maximum errors. Unknown error remains unknown rather than becoming zero.
    if any(b is None for b in bounds):return None
    if any(not math.isfinite(float(b)) or float(b)<0 for b in bounds):return None
    return sum(float(b) for b in bounds)


def fuse_target_evidence(track_result,evidence,anchor_seconds,settings):
    uncertainty=list(evidence.get('uncertainty',[]))
    result={'metrics':{'first_shot_seconds':None,'lethal_hit_seconds':None,'observable_response_ms':None, **{k:None for k in ('visual_response_to_shot','engagement_to_lethal_hit','visible_encounter','aim_response')}}, 'first_shot_seconds':None,'lethal_hit_seconds':None,'aim_start_seconds':None,'proposed_victim':None,'victim_name':None,'victim_association':'unassigned','victim_confidence':None,'action_anchors':[], 'feed_observations':evidence.get('feed_observations',[]),'uncertainty':uncertainty,'evidence':evidence}
    trust=bool(track_result.get('target_association_confident') and track_result.get('forward_agreement',False))
    shots=[s for s in evidence.get('shot_candidates',[]) if s.get('association')=='crosshair_target' and float(s.get('confidence',0))>=.8 and len(set(s.get('cues',[])))>=2]
    if trust and shots:
        shot=min(shots,key=lambda s:s['source_seconds']); first=float(shot['source_seconds'])
        result['first_shot_seconds']=result['metrics']['first_shot_seconds']=first
        result['action_anchors'].append({'kind':'first_shot','source_seconds':first})
        visible=track_result.get('first_visible_seconds')
        if visible is not None and track_result.get('visibility_transition_confirmed'):
            if first<visible: uncertainty.append('prefiring')
            else:
                response=first-float(visible); result['metrics']['observable_response_ms']=response*1000
                result['metrics']['visual_response_to_shot']={'seconds':response,'basis':'video_evidence','confidence':'supported','uncertainty_seconds':_interval_uncertainty(track_result.get('visibility_uncertainty_seconds'),shot.get('uncertainty_seconds'))}
    candidates=[c for c in evidence.get('owner_kill_candidates',[]) if abs(float(c['notification_seconds'])-anchor_seconds)<=float(settings.get('feed_anchor_tolerance_seconds',1)) and c.get('notification_onset_confirmed',True)]
    if len(candidates)==1:
        result['action_anchors'].append({'kind':'kill_notification','source_seconds':float(candidates[0]['notification_seconds'])})
    if len(candidates)>1: result['victim_association']='ambiguous'; uncertainty.append('competing_owner_kill_rows')
    elif len(candidates)==1 and trust and isinstance(track_result.get('object_terminal_evidence'),dict) and track_result['object_terminal_evidence'].get('confirmed') and track_result['object_terminal_evidence'].get('source_seconds') is not None and 0 <= candidates[0]['notification_seconds'] - float(track_result['object_terminal_evidence']['source_seconds']) <= float(settings.get('notification_delay_max_seconds',1)):
        c=candidates[0]; result.update(proposed_victim=c['victim'],victim_name=c['victim'],victim_association='supported',victim_confidence=c['confidence'])
    elif candidates: uncertainty.append('feed_to_object_association_unverified')
    # Death notification time is not lethal-hit time. A separate terminal cue is mandatory.
    terminal=track_result.get('object_terminal_evidence')
    if trust and isinstance(terminal,dict) and terminal.get('confirmed') and terminal.get('kind')=='lethal_hit' and terminal.get('source_seconds') is not None:
        lethal=float(terminal['source_seconds']); result['lethal_hit_seconds']=result['metrics']['lethal_hit_seconds']=lethal
        result['action_anchors'].append({'kind':'lethal_hit','source_seconds':lethal})
        if result['first_shot_seconds'] is not None and lethal>=result['first_shot_seconds']:
            result['metrics']['engagement_to_lethal_hit']={'seconds':lethal-result['first_shot_seconds'],'basis':'video_evidence','confidence':'supported','uncertainty_seconds':_interval_uncertainty(shot.get('uncertainty_seconds'),terminal.get('uncertainty_seconds'))}
    visible=track_result.get('first_visible_seconds')
    if trust and track_result.get('aim_start_seconds') is not None:
        aim=float(track_result['aim_start_seconds']);result['aim_start_seconds']=aim
        result['action_anchors'].append({'kind':'camera_aim_correction','source_seconds':aim})
        if visible is not None and track_result.get('visibility_transition_confirmed') and aim>=visible:
            result['metrics']['aim_response']={'seconds':aim-float(visible),'basis':'video_evidence','confidence':'camera_motion_supported','uncertainty_seconds':_interval_uncertainty(track_result.get('visibility_uncertainty_seconds'),track_result.get('aim_uncertainty_seconds'))}
    if trust and visible is not None and track_result.get('visibility_transition_confirmed') and result['lethal_hit_seconds'] is not None and result['lethal_hit_seconds']>=visible:
        result['metrics']['visible_encounter']={'seconds':result['lethal_hit_seconds']-float(visible),'basis':'video_evidence','confidence':'supported','uncertainty_seconds':_interval_uncertainty(track_result.get('visibility_uncertainty_seconds'),terminal.get('uncertainty_seconds'))}
    return result


def _mask_bounds(mask):
    mask=np.asarray(mask,dtype=bool).squeeze()
    if mask.ndim!=2:return None
    yy,xx=np.nonzero(mask)
    if len(xx)<8:return None
    return [int(xx.min()),int(yy.min()),int(np.ptp(xx)+1),int(np.ptp(yy)+1)]


def _calibrated_hits(frames,masks,settings):
    region=settings.get('hit_marker_region');color=settings.get('hit_marker_color_bgr')
    if not region or color is None:return []
    color=np.asarray(color,dtype=float)
    if color.shape!=(3,):return []
    previous=0;hits=[]
    tolerance=float(settings.get('hit_marker_color_tolerance',25))
    minimum=int(settings.get('hit_marker_min_pixels',4))
    for (timestamp,frame),mask in zip(frames,masks):
        crop,x,y=_region(frame,region)
        if not crop.size:continue
        matching=np.max(np.abs(crop.astype(float)-color),axis=2)<=tolerance
        count=int(matching.sum());box=_mask_bounds(mask)
        # Match a calibrated localized HUD cue only when the tracked target
        # occupies the crosshair. A global red flash is not target-hit evidence.
        h,w=np.asarray(mask).shape
        cx,cy=w//2,h//2
        widespread=(np.max(np.abs(frame.astype(float)-color),axis=2)<=tolerance).mean()>.01
        if count-previous>=minimum and not widespread and box and mask[cy,cx]:
            hits.append({'source_seconds':float(timestamp),'confidence':None,'confidence_basis':'configured_color_and_geometry_match','cues':['calibrated_hit_marker','crosshair_target'],'association':'crosshair_target','uncertainty_seconds':None})
        previous=count
    return hits


def _camera_aim_start(frames,masks):
    supported=[]
    for i in range(1,len(frames)):
        previous,current=frames[i-1][1],frames[i][1]
        a,b=_mask_bounds(masks[i-1]),_mask_bounds(masks[i])
        if a is None or b is None or previous.shape!=current.shape:continue
        h,w=previous.shape[:2]
        feature_mask=np.zeros((h,w),np.uint8);feature_mask[int(h*.25):int(h*.78),int(w*.1):int(w*.9)]=255
        for box in (a,b):
            x,y,bw,bh=box;feature_mask[max(0,y-6):min(h,y+bh+6),max(0,x-6):min(w,x+bw+6)]=0
        gray0=cv2.cvtColor(previous,cv2.COLOR_BGR2GRAY);gray1=cv2.cvtColor(current,cv2.COLOR_BGR2GRAY)
        points=cv2.goodFeaturesToTrack(gray0,80,.03,7,mask=feature_mask)
        if points is None or len(points)<12:continue
        moved,status,error=cv2.calcOpticalFlowPyrLK(gray0,gray1,points,None,winSize=(21,21),maxLevel=3)
        if moved is None:continue
        valid=(status.ravel()==1)&(error.ravel()<20)
        vectors=(moved-points).reshape(-1,2)[valid]
        if len(vectors)<12:continue
        flow=np.median(vectors,axis=0);residual=np.linalg.norm(vectors-flow,axis=1)
        if np.mean(residual<2)<.7 or np.linalg.norm(flow)<.7:continue
        old=np.array([a[0]+a[2]/2-w/2,a[1]+a[3]/2-h/2]);new=np.array([b[0]+b[2]/2-w/2,b[1]+b[3]/2-h/2])
        if np.linalg.norm(old)<8 or np.linalg.norm(new)>=np.linalg.norm(old)-1:continue
        cosine=float(np.dot(flow,-old)/(np.linalg.norm(flow)*np.linalg.norm(old)))
        if cosine<.7 or np.linalg.norm((new-old)-flow)>max(3,np.linalg.norm(flow)*.5):continue
        supported.append(i)
    for a,b in zip(supported,supported[1:]):
        if b==a+1:return float(frames[a][0]),float(frames[a][0]-frames[a-1][0])
    return None,None


def _mask_orientation(mask):
    yy,xx=np.nonzero(np.asarray(mask,dtype=bool))
    if len(xx)<12:return None
    covariance=np.cov(np.stack([xx,yy]));values,vectors=np.linalg.eigh(covariance)
    if values[-1]/max(values[0],1)<1.8:return None
    axis=vectors[:,-1];return abs(float(np.degrees(np.arctan2(axis[1],axis[0]))))%180


def _particle_burst(previous,current,box):
    x,y,w,h=box;height,width=current.shape[:2]
    x0=max(0,x-8);x1=min(width,x+w+8);y0=max(0,y-8);y1=min(height,y+h+8)
    a=previous[y0:y1,x0:x1];b=current[y0:y1,x0:x1]
    if not b.size:return False
    white=lambda f:(f.min(axis=2)>225)&(np.ptp(f.astype(float),axis=2)<25)
    newly_white=(white(b)&~white(a)).astype(np.uint8)
    _,_,stats,_=cv2.connectedComponentsWithStats(newly_white)
    cubes=[s for s in stats[1:] if 2<=s[2]<=max(20,w*.25) and 2<=s[3]<=max(20,h*.25) and .5<=s[2]/s[3]<=2 and s[4]/(s[2]*s[3])>.6]
    return len(cubes)>=3


def analyze_target_actions(frames,masks,evidence,settings):
    """Corroborate configured hit + persistent body collapse, never mere loss.

    Configuration is installation-specific. An uncalibrated marker leaves
    terminal evidence empty. The result is still a reviewable video proposal.
    """
    result={'object_terminal_evidence':None,'aim_start_seconds':None,'aim_uncertainty_seconds':None,'damage_candidates':[],'uncertainty':[]}
    if len(frames)!=len(masks) or not frames:return result
    aim,aim_uncertainty=_camera_aim_start(frames,masks)
    result['aim_start_seconds']=aim;result['aim_uncertainty_seconds']=aim_uncertainty
    if aim is None:result['uncertainty'].append('camera_aim_correction_unverified')
    hits=_calibrated_hits(frames,masks,settings);result['damage_candidates']=hits
    if not hits:result['uncertainty'].append('calibrated_target_hit_unavailable')
    bounds=[_mask_bounds(m) for m in masks]
    persistence=max(3,int(settings.get('collapse_persistence_frames',3)))
    for i in range(1,len(bounds)-persistence+1):
        old=bounds[i-1];new=bounds[i]
        if old is None or new is None:continue
        # Standing-to-wide-low geometry must remain visible in both tracked
        # directions (the caller gates forward agreement). Crouching alone is
        # insufficient; require a hit and a single independent owner feed row.
        if old[3]<old[2]*1.5:continue
        sustained=bounds[i:i+persistence]
        if any(b is None for b in sustained):continue
        low=float(settings.get('collapse_height_ratio',.45));wide=float(settings.get('collapse_width_ratio',1.4))
        collapsed=all(b[3]<=old[3]*low and b[2]>=old[2]*wide and b[2]>=b[3]*1.4 for b in sustained)
        old_angle=_mask_orientation(masks[i-1]);angles=[_mask_orientation(m) for m in masks[i:i+persistence]]
        tilted=old_angle is not None and all(a is not None and min(abs(a-old_angle),180-abs(a-old_angle))>=30 for a in angles)
        particles=_particle_burst(frames[i-1][1],frames[i][1],new)
        if not collapsed and not (tilted and particles):continue
        old_center=np.array([old[0]+old[2]/2,old[1]+old[3]/2])
        if any(np.linalg.norm(np.array([b[0]+b[2]/2,b[1]+b[3]/2])-old_center)>old[3]*.6 for b in sustained):continue
        collapse_time=float(frames[i][0])
        related_hits=[hit for hit in hits if 0<=collapse_time-hit['source_seconds']<=.35]
        if not related_hits:continue
        hit=max(related_hits,key=lambda h:h['source_seconds'])
        related_shots=[shot for shot in evidence.get('shot_candidates',[]) if shot.get('association')=='crosshair_target' and len(set(shot.get('cues',[])))>=2 and abs(shot['source_seconds']-hit['source_seconds'])<=.15]
        if not related_shots:continue
        feed=[c for c in evidence.get('owner_kill_candidates',[]) if 0<=c['notification_seconds']-hit['source_seconds']<=float(settings.get('notification_delay_max_seconds',1)) and c.get('notification_onset_confirmed',True)]
        if len(feed)!=1:continue
        result['object_terminal_evidence']={'kind':'lethal_hit','confirmed':True,'source_seconds':hit['source_seconds'],'collapse_seconds':collapse_time,'uncertainty_seconds':max(float(frames[i][0]-frames[i-1][0]),float(frames[i+persistence-1][0]-frames[i][0])),'cues':['calibrated_target_hit','persistent_body_collapse' if collapsed else 'persistent_body_tilt','unique_owner_kill_feed','associated_shot']+(['localized_death_particles'] if particles else []),'victim':feed[0]['victim'],'timestamp_basis':'first_local_hit_feedback','source_interval':[float(related_shots[-1].get('source_interval',[related_shots[-1]['source_seconds']])[0]),hit['source_seconds']]}
        result['object_terminal_evidence']['uncertainty_seconds']=max(result['object_terminal_evidence']['uncertainty_seconds'],hit['source_seconds']-result['object_terminal_evidence']['source_interval'][0])
        break
    if result['object_terminal_evidence'] is None:result['uncertainty'].append('terminal_transition_unverified')
    return result
