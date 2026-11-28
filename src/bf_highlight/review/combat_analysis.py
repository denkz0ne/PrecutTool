"""Independent optional combat jobs, persisted additively without schema changes."""
from __future__ import annotations
import hashlib
import json
import math
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, asynccontextmanager
from pathlib import Path
from fastapi import APIRouter, HTTPException
from ..db import connect
from ..config import project_path
from .combat_tracking import decode_window, track_frames
from . import combat_runtime

DEFAULTS={'enabled':False,'auto_after_basic':False,'backend':'opencv_template','lookback_seconds':2.0,'post_anchor_seconds':.5,'minimum_track_confidence':.85,'cache_budget_mb':128,'player_name':'','player_aliases':[], 'runtime_python':'','model_path':'','model_config':'configs/sam2.1/sam2.1_hiera_t.yaml','device':'auto','quality':'balanced','timeout_seconds':300,'killfeed_roi':None,'killfeed_calibrated':False,'ammo_region':None,'muzzle_region':None,'ocr_min_confidence':.8,'feed_consensus_frames':2}
DEFAULTS.update(hit_marker_region=None,hit_marker_color_bgr=None,hit_marker_color_tolerance=25,hit_marker_min_pixels=4,collapse_height_ratio=.45,collapse_width_ratio=1.4,collapse_persistence_frames=3,feed_sample_fps=10,ocr_threads=1)
DEFAULTS.update(owner_feed_compact=False,local_kill_region=None,ammo_sample_fps=30)
DEFAULTS.update(font_atlas_path='',font_min_iou=.55,font_min_margin=.04)
DEFAULTS.update(minimum_candidate_score=.80)
VERSION='combat-automatic-2'


def number(value,low,high):
    if isinstance(value,bool) or not isinstance(value,(float,int)) or not low<=value<=high or not math.isfinite(value):raise ValueError(f'Expected a finite number between {low} and {high}.')
    return float(value)


def validate_settings(values,*,require_runtime=True):
    if not isinstance(values,dict):raise ValueError('Settings must be an object.')
    if set(values)-set(DEFAULTS):raise ValueError('Unknown combat setting.')
    result={**DEFAULTS,**values}
    for key in ('enabled','auto_after_basic','killfeed_calibrated','owner_feed_compact'):
        if not isinstance(result[key],bool):raise ValueError(f'{key} must be boolean.')
    if result['backend'] not in ('opencv_template','sam2'):raise ValueError('Unsupported combat backend.')
    if result['device'] not in ('auto','cuda','cpu'):raise ValueError('Device must be auto, cuda or cpu.')
    if result['quality'] not in ('fast','balanced','detailed'):raise ValueError('Quality must be fast, balanced or detailed.')
    for key in ('runtime_python','model_path','model_config','font_atlas_path'):
        if not isinstance(result[key],str) or len(result[key])>1024 or '\x00' in result[key]:raise ValueError(f'Invalid {key}.')
    runtime=result['runtime_python']
    if result['font_atlas_path'] and (Path(result['font_atlas_path']).suffix.lower() not in ('.png','.jar') or (require_runtime and not Path(result['font_atlas_path']).is_file())):raise ValueError('Font source must be an existing local PNG atlas or Minecraft Java client JAR.')
    for key in ('font_min_iou','font_min_margin'):result[key]=number(result[key],0,1)
    if runtime and ((require_runtime and not Path(runtime).is_file()) or Path(runtime).suffix.lower() not in ('.exe','') or not Path(runtime).name.lower().startswith('python')):raise ValueError('runtime_python must point to an existing Python executable.')
    for key in ('killfeed_roi','ammo_region','muzzle_region','hit_marker_region','local_kill_region'):
        roi=result[key]
        if roi is not None:
            if not isinstance(roi,list) or len(roi)!=4:raise ValueError(f'{key} must be normalized [x,y,width,height].')
            roi=[number(v,0,1) for v in roi]
            if roi[2]<=0 or roi[3]<=0 or roi[0]+roi[2]>1 or roi[1]+roi[3]>1:raise ValueError(f'{key} must fit the source image.')
            result[key]=roi
    if result['killfeed_calibrated'] and result['killfeed_roi'] is None:raise ValueError('Calibrated killfeed requires a region.')
    for key,bounds in {'lookback_seconds':(.1,10),'post_anchor_seconds':(0,3),'minimum_track_confidence':(.5,.99),'minimum_candidate_score':(.5,.99),'cache_budget_mb':(16,1024),'timeout_seconds':(5,1800),'ocr_min_confidence':(.5,.99)}.items():result[key]=number(result[key],*bounds)
    if isinstance(result['feed_consensus_frames'],bool) or not isinstance(result['feed_consensus_frames'],int) or not 2<=result['feed_consensus_frames']<=10:raise ValueError('feed_consensus_frames must be an integer between 2 and 10.')
    for key,bounds in {'feed_sample_fps':(1,30),'ammo_sample_fps':(1,60),'collapse_height_ratio':(.1,.9),'collapse_width_ratio':(1,4)}.items():result[key]=number(result[key],*bounds)
    for key,bounds in {'hit_marker_color_tolerance':(0,100),'hit_marker_min_pixels':(1,10000),'collapse_persistence_frames':(2,30),'ocr_threads':(1,4)}.items():
        if isinstance(result[key],bool) or not isinstance(result[key],int) or not bounds[0]<=result[key]<=bounds[1]:raise ValueError(f'{key} must be an integer between {bounds[0]} and {bounds[1]}.')
    color=result['hit_marker_color_bgr']
    if color is not None and (not isinstance(color,list) or len(color)!=3 or any(isinstance(v,bool) or not isinstance(v,int) or not 0<=v<=255 for v in color)):raise ValueError('Hit marker color must be [blue,green,red] integers from 0 to 255.')
    if not isinstance(result['player_name'],str) or len(result['player_name'])>80:raise ValueError('Player name must be at most 80 characters.')
    if not isinstance(result['player_aliases'],list) or len(result['player_aliases'])>20 or any(not isinstance(n,str) or len(n)>80 for n in result['player_aliases']):raise ValueError('Player aliases must contain at most 20 names.')
    return result


def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


METRIC_ANCHORS={'visual_response_to_shot':('first_visible_seconds','first_shot_seconds'),'engagement_to_lethal_hit':('first_shot_seconds','lethal_hit_seconds'),'visible_encounter':('first_visible_seconds','lethal_hit_seconds'),'aim_response':('first_visible_seconds','aim_start_seconds')}


def validate_result(result,video):
    """Treat the sidecar as a protocol boundary and abstain on unsupported claims."""
    if not isinstance(result,dict):raise ValueError('Invalid combat result.')
    result=json.loads(json.dumps(result,allow_nan=False))
    for key in ('first_visible_seconds','first_shot_seconds','lethal_hit_seconds','aim_start_seconds','hud_notification_seconds'):
        if result.get(key) is not None:number(result[key],0,video['duration'])
        else:result[key]=None
    track=result.get('track',[])
    if not isinstance(track,list) or len(track)>1800:raise ValueError('Combat track exceeds its resource limit.')
    previous=-1
    for sample in track:
        if not isinstance(sample,dict):raise ValueError('Invalid track sample.')
        timestamp=number(sample.get('time_seconds'),0,video['duration'])
        if timestamp<=previous:raise ValueError('Track timestamps must increase.')
        previous=timestamp
        number(sample.get('confidence'),0,1)
        box=sample.get('box')
        if not isinstance(box,list) or len(box)!=4:raise ValueError('Invalid source track box.')
        x,y,w,h=[number(v,0,max(video['width'],video['height'])) for v in box]
        if w<=0 or h<=0 or x+w>video['width'] or y+h>video['height']:raise ValueError('Track box exceeds source bounds.')
    victim=result.get('victim_name')
    if victim is not None and (not isinstance(victim,str) or len(victim)>80):raise ValueError('Invalid victim name.')
    supported=result.get('target_association_confident') is True
    if not supported or result.get('victim_association')!='supported':result['victim_name']=None
    metrics={}
    raw_metrics=result.get('metrics',{})
    if not isinstance(raw_metrics,dict):raise ValueError('Invalid combat metrics.')
    for name,(start,end) in METRIC_ANCHORS.items():
        metric=raw_metrics.get(name)
        if not metric or not supported or (start=='first_visible_seconds' and result.get('visibility_transition_confirmed') is not True):continue
        a,b=result.get(start),result.get(end)
        if a is None or b is None or b<a:continue
        if not isinstance(metric,dict):raise ValueError('Invalid combat metric.')
        seconds=number(metric.get('seconds'),0,video['duration'])
        if abs(seconds-(b-a))>.000001:raise ValueError('Metric differs from its source anchors.')
        if metric.get('uncertainty_seconds') is not None:number(metric['uncertainty_seconds'],0,video['duration'])
        metrics[name]=metric
    result['metrics']=metrics
    result['prefiring']=result.get('first_shot_seconds') is not None and result.get('first_visible_seconds') is not None and result['first_shot_seconds']<result['first_visible_seconds']
    return result


class CombatService:
    def __init__(self,database):
        self.database=Path(database); self.lock=threading.RLock(); self.executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix='combat'); self.cancellations={}; self.closed=False
        self.setup=combat_runtime.SetupCoordinator(self.settings)
        self.capability_lock=threading.Lock();self.capability_cache=None
        with closing(connect(self.database)) as db:
            rows=db.execute("SELECT key,value_json FROM app_settings WHERE key LIKE 'combat_job:%'").fetchall()
        for row in rows:
            job=json.loads(row['value_json'])
            if job['state'] in ('running','queued'):
                job.update(state='interrupted',error='Application ended before this job completed. Retry explicitly.');self.write(row['key'],job)

    def read(self,key,default=None):
        with closing(connect(self.database)) as db:row=db.execute('SELECT value_json FROM app_settings WHERE key=?',(key,)).fetchone()
        return json.loads(row['value_json']) if row else default

    def write(self,key,value):
        with closing(connect(self.database)) as db:
            db.execute('INSERT INTO app_settings(key,value_json) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,updated_at=CURRENT_TIMESTAMP',(key,json.dumps(value,allow_nan=False)));db.commit()

    def settings(self,values=None):
        with self.lock:
            current=validate_settings(self.read('combat_settings',{}),require_runtime=False)
            if values is not None:
                current=validate_settings({**current,**values},require_runtime='runtime_python' in values);self.write('combat_settings',current)
            return current

    def source(self,request):
        with closing(connect(self.database)) as db:
            row=db.execute('SELECT * FROM videos WHERE id=?',(request['video_id'],)).fetchone()
            if not row:raise ValueError('Source video does not exist.')
            event=None
            if request.get('event_id') is not None:
                event=db.execute('SELECT * FROM events WHERE id=? AND video_id=?',(request['event_id'],request['video_id'])).fetchone()
                if not event:raise ValueError('Source event no longer exists; select the event again.')
            return dict(row),dict(event) if event else None

    def fingerprint(self,request):
        video,event=self.source(request); path=Path(video['path'])
        try:stat=path.stat();media=[stat.st_size,stat.st_mtime_ns]
        except OSError:media=None
        settings=self.settings();assets={}
        for key in ('model_path','runtime_python','font_atlas_path'):
            try:
                asset=Path(settings[key]).stat();assets[key]=[asset.st_size,asset.st_mtime_ns]
            except OSError:assets[key]=None
        return digest({'version':VERSION,'video':{key:video[key] for key in ('id','path','sha256','size_bytes','duration','fps','width','height')},'media':media,'event':event,'assets':assets,'settings':{key:value for key,value in settings.items() if key not in ('enabled','auto_after_basic')},'request':{key:value for key,value in request.items() if key!='rerun_job_id'}})

    def jobs(self):
        with closing(connect(self.database)) as db:rows=db.execute("SELECT value_json FROM app_settings WHERE key LIKE 'combat_job:%' ORDER BY updated_at DESC,key DESC").fetchall()
        return [self.get(json.loads(row['value_json'])['id']) for row in rows]

    def capabilities(self,refresh=False):
        settings=self.settings();assets={}
        for key in ('runtime_python','model_path'):
            try:
                stat=Path(settings[key]).stat();assets[key]=[stat.st_size,stat.st_mtime_ns]
            except OSError:assets[key]=None
        key=digest({'settings':settings,'assets':assets})
        with self.capability_lock:
            cached=self.capability_cache
            if not refresh and cached and cached['key']==key and time.monotonic()-cached['time']<60:return cached['value']
            value=combat_runtime.capabilities(settings)
            self.capability_cache={'key':key,'time':time.monotonic(),'value':value}
            return value

    def enqueue_batch(self,request):
        """Resolve every selection before enqueue; event identity stays explicit."""
        if not isinstance(request,dict) or set(request)-{'video_ids','event_ids','clip_ids'}:raise ValueError('Invalid batch selection.')
        if not request:raise ValueError('Select at least one source, clip or event.')
        for ids in request.values():
            if not isinstance(ids,list) or len(ids)>200 or any(isinstance(v,bool) or not isinstance(v,int) for v in ids):raise ValueError('Batch IDs must contain at most 200 integers.')
        events={}
        with closing(connect(self.database)) as db:
            for video_id in request.get('video_ids',[]):
                if not db.execute('SELECT 1 FROM videos WHERE id=?',(video_id,)).fetchone():raise ValueError('Source video does not exist.')
                for row in db.execute("SELECT * FROM events WHERE video_id=? AND lower(event_type)='kill' ORDER BY timestamp,id",(video_id,)):events[row['id']]=dict(row)
            for event_id in request.get('event_ids',[]):
                row=db.execute("SELECT * FROM events WHERE id=? AND lower(event_type)='kill'",(event_id,)).fetchone()
                if not row:raise ValueError('Selected Kill event does not exist.')
                events[row['id']]=dict(row)
            for clip_id in request.get('clip_ids',[]):
                clip=db.execute('SELECT * FROM highlights WHERE id=?',(clip_id,)).fetchone()
                if not clip:raise ValueError('Selected clip does not exist.')
                for row in db.execute("SELECT * FROM events WHERE video_id=? AND timestamp BETWEEN ? AND ? AND lower(event_type)='kill' ORDER BY timestamp,id",(clip['video_id'],clip['start'],clip['end'])):events[row['id']]=dict(row)
        with self.lock:
            # Queue capacity is validated before making any batch changes.
            active=sum(j['state'] in ('queued','running') for j in self.jobs())
            requests=[{'video_id':row['video_id'],'event_id':row['id'],'anchor_seconds':row['timestamp']} for row in sorted(events.values(),key=lambda v:(v['video_id'],v['timestamp'],v['id']))]
            known={j.get('fingerprint') for j in self.jobs() if j['state'] in ('queued','running','completed')}
            needed=sum(self.fingerprint(r) not in known for r in requests)
            if active+needed>20:raise ValueError('Combat queue is full; select a smaller batch.')
            return {'jobs':[self.enqueue(r) for r in requests]}

    def after_basic(self,video_id):
        settings=self.settings()
        if not settings['enabled'] or not settings['auto_after_basic']:return {'jobs':[],'skipped':True}
        return self.enqueue_batch({'video_ids':[video_id]})

    def get(self,job_id):
        job=self.read('combat_job:'+job_id)
        if job is None:raise KeyError(job_id)
        try:job['stale']=job.get('fingerprint')!=self.fingerprint(job['request'])
        except (ValueError,KeyError):job['stale']=True
        return job

    def enqueue(self,request):
        with self.lock:
            settings=self.settings()
            if not settings['enabled']:raise ValueError('Advanced combat analysis is disabled. Enable it explicitly in Settings.')
            if self.closed:raise ValueError('Combat worker is shutting down.')
            if not isinstance(request,dict) or set(request)-{'video_id','event_id','anchor_seconds','seed','rerun_job_id'}:raise ValueError('Invalid job request.')
            if isinstance(request.get('video_id'),bool) or not isinstance(request.get('video_id'),int):raise ValueError('video_id must be an integer.')
            if request.get('event_id') is not None and (isinstance(request['event_id'],bool) or not isinstance(request['event_id'],int)):raise ValueError('event_id must be an integer.')
            video,event=self.source(request)
            if event and str(event['event_type']).lower()!='kill':raise ValueError('Combat analysis supports Kill events only.')
            request=dict(request)
            request['anchor_seconds']=number(request.get('anchor_seconds',event['timestamp'] if event else None),0,video['duration'])
            if event:
                if abs(request['anchor_seconds']-event['timestamp'])>.025:raise ValueError('The anchor must match the selected Kill event. Clear the event selection for a manual anchor.')
                request['anchor_seconds']=event['timestamp']
            seed=request.get('seed')
            if seed is not None:
                if not isinstance(seed,dict) or set(seed)-{'time_seconds','box','confirmed'}:raise ValueError('Invalid seed.')
                number(seed.get('time_seconds'),max(0,request['anchor_seconds']-settings['lookback_seconds']),min(video['duration'],request['anchor_seconds']+settings['post_anchor_seconds']))
                box=seed.get('box')
                if not isinstance(box,list) or len(box)!=4:raise ValueError('Seed box is [x,y,width,height] in source pixels.')
                for val in box:number(val,0,max(video['width'],video['height']))
                x,y,width,height=box
                if width<4 or height<4 or x+width>video['width'] or y+height>video['height']:
                    raise ValueError('Seed box must fit inside the source frame and be at least 4 pixels wide/high.')
                cache_scale=min(1,480/video['width'])
                if round(width*cache_scale)<4 or round(height*cache_scale)<4:
                    raise ValueError('Seed box is too small at tracking resolution; select a larger target.')
                if not isinstance(seed.get('confirmed',False),bool):raise ValueError('Seed confirmed must be boolean.')
            fingerprint=self.fingerprint(request)
            deduplicate_states=('queued','running') if request.get('rerun_job_id') else ('queued','running','completed')
            for job in self.jobs():
                if job.get('fingerprint')==fingerprint and job['state'] in deduplicate_states:return job
            if sum(j['state'] in ('queued','running') for j in self.jobs())>=20:raise ValueError('Combat queue is full; wait or cancel a job.')
            review={'state':'proposed','corrections':{}}
            previous=request.get('rerun_job_id')
            if previous:
                old=self.get(str(previous))
                if old['video_id']!=request['video_id'] or old['request'].get('event_id')!=request.get('event_id'):raise ValueError('Rerun must refer to the same source and event.')
                old_review=old.get('review',{})
                review={'state':'proposed','corrections':dict(old_review.get('corrections',{})),'previous_review_state':old_review.get('state','proposed')}
            job={'id':uuid.uuid4().hex,'video_id':request['video_id'],'state':'queued','progress':0,'request':request,'fingerprint':fingerprint,'version':VERSION,'settings':settings,'result':None,'review':review,'error':''}
            self.write('combat_job:'+job['id'],job);cancel=threading.Event();self.cancellations[job['id']]=cancel
            self.executor.submit(self.run,job['id'],cancel)
            return job

    def run(self,job_id,cancel):
        try:
            with self.lock:
                job=self.get(job_id)
                if cancel.is_set():return
                job.update(state='running',progress=.05,phase='prepare' if job['settings']['backend']=='sam2' else 'decode',started_at=time.time());self.write('combat_job:'+job_id,job)
            request=job['request'];settings=job['settings'];video,event=self.source(request);anchor=request['anchor_seconds']
            if settings['backend']=='sam2':
                def progress(value,phase):
                    with self.lock:
                        current=self.get(job_id)
                        if current['state']=='running':
                            percent = min(99, max(round(current['progress'] * 100), round(value * 100)))
                            if percent != round(current['progress'] * 100) or phase != current.get('phase'):
                                current.update(progress=percent / 100,phase=phase)
                                self.write('combat_job:'+job_id,current)
                result=combat_runtime.run_analysis(settings,{'operation':'analyze','source_path':video['path'],'anchor_seconds':anchor,'seed':request.get('seed'),'video':{key:video[key] for key in ('width','height','fps','duration')},'event':{'id':event['id'],'timestamp':event['timestamp'],'type':event['event_type']} if event else None},cancel,progress)
                result=validate_result(result,video)
                with self.lock:
                    current=self.get(job_id);current.update(state='cancelled' if cancel.is_set() else 'completed',progress=1,result=result,finished_at=time.time());self.write('combat_job:'+job_id,current)
                return
            frames=decode_window(video['path'],max(0,anchor-settings['lookback_seconds']),min(video['duration'],anchor+settings['post_anchor_seconds']),cancel,settings['cache_budget_mb'])
            seed=request.get('seed')
            scale_x=video['width']/frames[0][1].shape[1];scale_y=video['height']/frames[0][1].shape[0]
            if seed is not None:
                seed={**seed,'box':[round(seed['box'][0]/scale_x),round(seed['box'][1]/scale_y),round(seed['box'][2]/scale_x),round(seed['box'][3]/scale_y)]}
            if seed is None:
                frame=frames[min(range(len(frames)),key=lambda i:abs(frames[i][0]-anchor))];height,width=frame[1].shape[:2]
                seed={'time_seconds':frame[0],'box':[width//2-16,height//2-24,32,48],'confirmed':False}
            result=track_frames(frames,seed,settings['minimum_track_confidence'],cancel)
            for sample in result['track']:
                sample['box']=[round(value*scale) for value,scale in zip(sample['box'],[scale_x,scale_y,scale_x,scale_y])]
            seed={**seed,'box':[round(value*scale) for value,scale in zip(seed['box'],[scale_x,scale_y,scale_x,scale_y])]}
            result['tracking_resolution']=[frames[0][1].shape[1],frames[0][1].shape[0]]
            result.update(hud_notification_seconds=anchor,lethal_hit_seconds=None,first_shot_seconds=None,aim_start_seconds=None,feed_observations=[],source_timestamp_policy='decoded_presentation_timestamps',decoded_frames=len(frames),seed=seed)
            with self.lock:
                # Review can be edited while the worker runs; preserve latest version.
                job=self.get(job_id);job.update(state='cancelled' if cancel.is_set() else 'completed',progress=1,result=result,finished_at=time.time());self.write('combat_job:'+job_id,job)
        except Exception as exc:
            with self.lock:
                job=self.get(job_id);job.update(state='cancelled' if cancel.is_set() or isinstance(exc,InterruptedError) else 'failed',error=str(exc)[:1000],finished_at=time.time());self.write('combat_job:'+job_id,job)
        finally:
            with self.lock:self.cancellations.pop(job_id,None)

    def cancel(self,job_id):
        with self.lock:
            job=self.get(job_id)
            if job['state'] in ('queued','running'):
                event=self.cancellations.get(job_id)
                if event:event.set()
                job.update(state='cancelled',finished_at=time.time());self.write('combat_job:'+job_id,job)
            return self.get(job_id)

    def review(self,job_id,values):
        with self.lock:
            job=self.get(job_id)
            if not isinstance(values,dict) or set(values)-{'state','corrections'}:raise ValueError('Invalid review.')
            state=values.get('state','proposed')
            if state not in ('accepted','rejected','proposed'):raise ValueError('Invalid review state.')
            corrections=values.get('corrections',{})
            if not isinstance(corrections,dict) or set(corrections)-{'victim_name','first_visible_seconds','first_shot_seconds','lethal_hit_seconds','aim_start_seconds'}:raise ValueError('Invalid corrections.')
            video,_=self.source(job['request'])
            for key,value in corrections.items():
                if value is None:continue
                if key=='victim_name':
                    if not isinstance(value,str) or len(value)>80:raise ValueError('Victim name must be at most 80 characters.')
                else:number(value,0,video['duration'])
            previous=job.get('review',{}).get('corrections',{});merged={**previous,**corrections}
            # A shot before first visibility is legitimate prefiring, not a negative response time.
            ordered=[merged[key] for key in ('aim_start_seconds','first_shot_seconds','lethal_hit_seconds') if merged.get(key) is not None]
            if any(end<start for start,end in zip(ordered,ordered[1:])):raise ValueError('Corrected anchors must be chronological.')
            effective={**(job.get('result') or {}),**merged};metrics={}
            for name,(start,end) in METRIC_ANCHORS.items():
                a,b=effective.get(start),effective.get(end)
                if a is None or b is None or b<a:continue
                manual=start in merged or end in merged
                if not manual:
                    if name in effective.get('metrics',{}):metrics[name]=effective['metrics'][name]
                    continue
                if (start not in merged or end not in merged) and effective.get('target_association_confident') is not True:continue
                # An AI visibility boundary remains unsupported unless confirmed by its engine.
                if start=='first_visible_seconds' and start not in merged and effective.get('visibility_transition_confirmed') is not True:continue
                metrics[name]={'seconds':b-a,'basis':'manual_correction','confidence':'user_confirmed' if state=='accepted' else 'unconfirmed'}
            prefiring=effective.get('first_visible_seconds') is not None and effective.get('first_shot_seconds') is not None and effective['first_shot_seconds']<effective['first_visible_seconds']
            result=job.get('result') or {}
            accepted_name=result.get('victim_name') if state=='accepted' and result.get('victim_association')=='supported' and result.get('target_association_confident') is True else None
            job['review']={'state':state,'corrections':merged,'metrics':metrics,'prefiring':prefiring,'accepted_victim_name':accepted_name};self.write('combat_job:'+job_id,job)
            return self.get(job_id)

    def accepted_victim(self,video_id,event_id=None,timestamp=None):
        """Return one unambiguous accepted manual identity for naming, else empty."""
        names=set()
        jobs=self.jobs();superseded=set()
        for candidate in jobs:
            if candidate.get('state')=='completed' and not candidate.get('stale') and candidate.get('review',{}).get('state')=='accepted':
                ancestor=candidate.get('request',{}).get('rerun_job_id');seen=set()
                while ancestor and ancestor not in seen:
                    superseded.add(ancestor);seen.add(ancestor)
                    ancestor_job=next((j for j in jobs if j['id']==ancestor),None)
                    ancestor=ancestor_job.get('request',{}).get('rerun_job_id') if ancestor_job else None
        for job in jobs:
            if job['id'] in superseded:continue
            review=job.get('review',{})
            if job.get('video_id')!=video_id or job.get('stale') or job.get('state')!='completed' or review.get('state')!='accepted':continue
            request=job.get('request',{})
            bound_event=request.get('event_id')
            matches=event_id is not None and bound_event==event_id
            if not matches and bound_event is None and timestamp is not None:
                matches=abs(request.get('anchor_seconds',-999)-timestamp)<=.025
            if not matches:continue
            corrections=review.get('corrections',{})
            if 'victim_name' in corrections:name=corrections['victim_name']
            else:
                # Freeze the explicitly reviewed identity; rerunning AI cannot accept a new name.
                name=review.get('accepted_victim_name')
            if isinstance(name,str) and name.strip():names.add(name.strip())
        return next(iter(names)) if len(names)==1 else ''

    def close(self):
        self.setup.close()
        with self.lock:
            self.closed=True
            for event in self.cancellations.values():event.set()
        self.executor.shutdown(wait=False,cancel_futures=True)


def attach_combat_routes(app,config):
    service=CombatService(project_path(config,config['paths']['database']));app.state.combat_service=service
    @asynccontextmanager
    async def combat_lifespan(application):
        try:
            yield
        finally:
            service.close()
    router=APIRouter(lifespan=combat_lifespan)
    def invoke(function,*args):
        try:return function(*args)
        except KeyError as exc:raise HTTPException(404,'Combat job not found.') from exc
        except (ValueError,TypeError) as exc:raise HTTPException(422,str(exc)) from exc
    @router.get('/api/combat/capabilities')
    def get_capabilities():return service.capabilities()
    @router.post('/api/combat/capabilities')
    def probe_capabilities():return service.capabilities(refresh=True)
    @router.get('/api/combat/settings')
    def get_settings():return {'settings':service.settings(),'defaults':DEFAULTS,'capabilities':service.capabilities()}
    @router.post('/api/combat/settings')
    def save_settings(body:dict):return {'settings':invoke(service.settings,body.get('settings',body))}
    @router.post('/api/combat/setup')
    def start_setup():return invoke(service.setup.start)
    @router.get('/api/combat/setup')
    def setup_status():return service.setup.status()
    @router.post('/api/combat/setup/cancel')
    def cancel_setup():return service.setup.cancel()
    @router.get('/api/combat/jobs')
    def get_jobs():return {'jobs':service.jobs()}
    @router.post('/api/combat/jobs')
    def enqueue(body:dict):return invoke(service.enqueue,body)
    @router.post('/api/combat/batches')
    def enqueue_batch(body:dict):return invoke(service.enqueue_batch,body)
    @router.get('/api/combat/jobs/{job_id}')
    def get_job(job_id:str):return invoke(service.get,job_id)
    @router.post('/api/combat/jobs/{job_id}/cancel')
    def cancel(job_id:str):return invoke(service.cancel,job_id)
    @router.post('/api/combat/jobs/{job_id}/review')
    def review(job_id:str,body:dict):return invoke(service.review,job_id,body)
    app.include_router(router)
    return service
