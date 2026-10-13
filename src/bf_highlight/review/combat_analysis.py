"""Independent optional combat jobs, persisted additively without schema changes."""
from __future__ import annotations
import hashlib
import json
import math
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, asynccontextmanager
from pathlib import Path
from fastapi import APIRouter, HTTPException
from ..db import connect
from ..config import project_path
from .combat_tracking import capabilities, decode_window, track_frames

DEFAULTS={'enabled':False,'auto_after_basic':False,'backend':'opencv_template','lookback_seconds':2.0,'post_anchor_seconds':.5,'minimum_track_confidence':.85,'cache_budget_mb':128,'player_name':'','player_aliases':[]}
VERSION='combat-prototype-1'


def number(value,low,high):
    if isinstance(value,bool) or not isinstance(value,(float,int)) or not low<=value<=high or not math.isfinite(value):raise ValueError(f'Expected a finite number between {low} and {high}.')
    return float(value)


def validate_settings(values):
    if not isinstance(values,dict):raise ValueError('Settings must be an object.')
    if set(values)-set(DEFAULTS):raise ValueError('Unknown combat setting.')
    result={**DEFAULTS,**values}
    for key in ('enabled','auto_after_basic'):
        if not isinstance(result[key],bool):raise ValueError(f'{key} must be boolean.')
    if result['auto_after_basic']:raise ValueError('Automatic analysis is not available in this prototype. Start an on-demand job.')
    if result['backend']!='opencv_template':raise ValueError('Backend is unavailable; no models are downloaded automatically.')
    for key,bounds in {'lookback_seconds':(.1,10),'post_anchor_seconds':(0,3),'minimum_track_confidence':(.5,.99),'cache_budget_mb':(16,256)}.items():result[key]=number(result[key],*bounds)
    if not isinstance(result['player_name'],str) or len(result['player_name'])>80:raise ValueError('Player name must be at most 80 characters.')
    if not isinstance(result['player_aliases'],list) or len(result['player_aliases'])>20 or any(not isinstance(n,str) or len(n)>80 for n in result['player_aliases']):raise ValueError('Player aliases must contain at most 20 names.')
    return result


def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


class CombatService:
    def __init__(self,database):
        self.database=Path(database); self.lock=threading.RLock(); self.executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix='combat'); self.cancellations={}; self.closed=False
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
            current=validate_settings(self.read('combat_settings',{}))
            if values is not None:
                current=validate_settings({**current,**values});self.write('combat_settings',current)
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
        return digest({'version':VERSION,'video':{key:video[key] for key in ('id','path','sha256','size_bytes','duration','fps','width','height')},'media':media,'event':event,'settings':{key:value for key,value in self.settings().items() if key not in ('enabled','auto_after_basic')},'request':{key:value for key,value in request.items() if key!='rerun_job_id'}})

    def jobs(self):
        with closing(connect(self.database)) as db:rows=db.execute("SELECT value_json FROM app_settings WHERE key LIKE 'combat_job:%' ORDER BY updated_at DESC,key DESC").fetchall()
        return [self.get(json.loads(row['value_json'])['id']) for row in rows]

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
            if event and str(event['event_type']).lower()!='kill':raise ValueError('This prototype supports Kill events only.')
            request=dict(request)
            request['anchor_seconds']=number(request.get('anchor_seconds',event['timestamp'] if event else None),0,video['duration'])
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
                review=old.get('review',review)
            job={'id':uuid.uuid4().hex,'video_id':request['video_id'],'state':'queued','progress':0,'request':request,'fingerprint':fingerprint,'version':VERSION,'settings':settings,'result':None,'review':review,'error':''}
            self.write('combat_job:'+job['id'],job);cancel=threading.Event();self.cancellations[job['id']]=cancel
            self.executor.submit(self.run,job['id'],cancel)
            return job

    def run(self,job_id,cancel):
        try:
            with self.lock:
                job=self.get(job_id)
                if cancel.is_set():return
                job.update(state='running',progress=.05);self.write('combat_job:'+job_id,job)
            request=job['request'];settings=job['settings'];video,_=self.source(request);anchor=request['anchor_seconds']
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
                job=self.get(job_id);job.update(state='cancelled' if cancel.is_set() else 'completed',progress=1,result=result);self.write('combat_job:'+job_id,job)
        except Exception as exc:
            with self.lock:
                job=self.get(job_id);job.update(state='cancelled' if cancel.is_set() or isinstance(exc,InterruptedError) else 'failed',error=str(exc)[:1000]);self.write('combat_job:'+job_id,job)
        finally:
            with self.lock:self.cancellations.pop(job_id,None)

    def cancel(self,job_id):
        with self.lock:
            job=self.get(job_id)
            if job['state'] in ('queued','running'):
                event=self.cancellations.get(job_id)
                if event:event.set()
                job['state']='cancelled';self.write('combat_job:'+job_id,job)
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
            ordered=[merged[key] for key in ('first_visible_seconds','aim_start_seconds','first_shot_seconds','lethal_hit_seconds') if merged.get(key) is not None]
            if any(end<start for start,end in zip(ordered,ordered[1:])):raise ValueError('Corrected anchors must be chronological.')
            metrics={}
            for name,start,end in [('visual_response_to_shot','first_visible_seconds','first_shot_seconds'),('engagement_to_lethal_hit','first_shot_seconds','lethal_hit_seconds'),('visible_encounter','first_visible_seconds','lethal_hit_seconds'),('aim_response','first_visible_seconds','aim_start_seconds')]:
                if merged.get(start) is not None and merged.get(end) is not None:
                    if merged[end]<merged[start]:raise ValueError('Corrected anchors must be chronological.')
                    metrics[name]={'seconds':merged[end]-merged[start],'basis':'manual_correction','confidence':'user_confirmed' if state=='accepted' else 'unconfirmed'}
            job['review']={'state':state,'corrections':merged,'metrics':metrics};self.write('combat_job:'+job_id,job)
            return self.get(job_id)

    def accepted_victim(self,video_id,event_id=None,timestamp=None):
        """Return one unambiguous accepted manual identity for naming, else empty."""
        names=set()
        for job in self.jobs():
            review=job.get('review',{})
            if job.get('video_id')!=video_id or job.get('stale') or job.get('state')!='completed' or review.get('state')!='accepted':continue
            request=job.get('request',{})
            bound_event=request.get('event_id')
            matches=event_id is not None and bound_event==event_id
            if not matches and bound_event is None and timestamp is not None:
                matches=abs(request.get('anchor_seconds',-999)-timestamp)<=.025
            if not matches:continue
            name=review.get('corrections',{}).get('victim_name')
            if isinstance(name,str) and name.strip():names.add(name.strip())
        return next(iter(names)) if len(names)==1 else ''

    def close(self):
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
    def get_capabilities():return capabilities()
    @router.get('/api/combat/settings')
    def get_settings():return {'settings':service.settings(),'defaults':DEFAULTS,'capabilities':capabilities()}
    @router.post('/api/combat/settings')
    def save_settings(body:dict):return {'settings':invoke(service.settings,body.get('settings',body))}
    @router.get('/api/combat/jobs')
    def get_jobs():return {'jobs':service.jobs()}
    @router.post('/api/combat/jobs')
    def enqueue(body:dict):return invoke(service.enqueue,body)
    @router.get('/api/combat/jobs/{job_id}')
    def get_job(job_id:str):return invoke(service.get,job_id)
    @router.post('/api/combat/jobs/{job_id}/cancel')
    def cancel(job_id:str):return invoke(service.cancel,job_id)
    @router.post('/api/combat/jobs/{job_id}/review')
    def review(job_id:str,body:dict):return invoke(service.review,job_id,body)
    app.include_router(router)
    return service
