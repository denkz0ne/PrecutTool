/* Experimental local analysis. Unknown response times remain empty, never zero. */
let combatSettings=null,combatJobs=[],combatCurrentJob=null,combatSeed=null,combatSeedStart=null,combatSeedSource=null,combatOverlay=null,combatReviewSource=null,combatJobRequest=0;
settingsCategories.push(['combat','Combat analysis (experimental)']);
async function combatRequest(url,method='GET',body){
 const response=await fetch(url,{method,headers:body?{'Content-Type':'application/json'}:undefined,body:body?JSON.stringify(body):undefined});const result=await response.json();
 if(!response.ok)throw new Error(typeof result.detail==='string'?result.detail:'Combat request failed');return result;
}
function combatField(id,label,value='',type='number'){
 return `<label class="field"><span>${label}</span><input id="${id}" type="${type}" ${type==='number'?'step="any" min="0"':''} value="${escapeHtml(String(value??''))}"></label>`;
}
const settingsBeforeCombat=renderSettingsView;
renderSettingsView=function(...args){
 for(const b of settingsView.querySelectorAll('[data-combat-hidden]')){b.hidden=false;delete b.dataset.combatHidden;}
 settingsBeforeCombat(...args);if(desktopWorkspace!=='settings')return;
 let section=document.getElementById('combatSettings');
 if(!section){section=document.createElement('section');section.id='combatSettings';section.className='settings-section';section.dataset.category='combat';settingsView.append(section);}
 section.hidden=settingsCategory!=='combat';section.classList.toggle('category-hidden',section.hidden);if(section.hidden)return;
 for(const id of ['saveGlobalSettings','revertGlobalSettings']){const b=document.getElementById(id);if(b){b.hidden=true;b.dataset.combatHidden='1';}}
 if(section.dataset.ready)return;section.dataset.ready='loading';
 section.innerHTML='<p>Loading analysis settings…</p>';
 combatRequest('/api/combat/settings').then(data=>{
  combatSettings=data.settings;section.dataset.ready='1';
  section.innerHTML=`<h3>Experimental local target tracking</h3><p class="panel-subtitle">Opt-in manual target tracking. Automatic target selection, killfeed victim identification and action timings are not yet validated. Unknown reaction times stay empty. Basic detection is unchanged. No model download.</p><label><input type="checkbox" id="combatEnabled" ${combatSettings.enabled?'checked':''}> Enable on-demand analysis</label>${combatField('combatLookback','Look back (seconds)',combatSettings.lookback_seconds)}${combatField('combatPost','After notification (seconds)',combatSettings.post_anchor_seconds)}${combatField('combatThreshold','Minimum template similarity',combatSettings.minimum_track_confidence)}${combatField('combatCache','Frame cache limit (MB)',combatSettings.cache_budget_mb)}<p>Backend: local OpenCV template prototype. Synthetic tracking verified; gameplay accuracy remains under evaluation. Automatic analysis after basic scan is unavailable.</p><div class="actions"><button id="saveCombatSettings">Save analysis settings</button><button id="resetCombatSettings">Reset defaults</button></div><span id="combatSettingsStatus" role="status"></span>`;
  document.getElementById('saveCombatSettings').onclick=async()=>{try{
   const settings={enabled:document.getElementById('combatEnabled').checked,lookback_seconds:Number(document.getElementById('combatLookback').value),post_anchor_seconds:Number(document.getElementById('combatPost').value),minimum_track_confidence:Number(document.getElementById('combatThreshold').value),cache_budget_mb:Number(document.getElementById('combatCache').value)};
   combatSettings=(await combatRequest('/api/combat/settings','POST',{settings})).settings;document.getElementById('combatSettingsStatus').textContent='Analysis settings saved';
  }catch(e){document.getElementById('combatSettingsStatus').textContent=e.message;}};
  document.getElementById('resetCombatSettings').onclick=async()=>{try{await combatRequest('/api/combat/settings','POST',{settings:data.defaults});section.dataset.ready='';renderSettingsView();}catch(e){document.getElementById('combatSettingsStatus').textContent=e.message;}};
 }).catch(e=>{section.innerHTML='';section.textContent=e.message;section.dataset.ready='';});
};
const combatReview=document.createElement('details');combatReview.id='combatReview';combatReview.className='settings-section combat-review';
combatReview.innerHTML=`<summary>Target & response analysis (experimental)</summary><p class="panel-subtitle">Choose a clear pre-kill frame and drag a target box. Tracking alone cannot establish first appearance or victim identity. Confirm anchors manually; leave unknown fields empty.</p><label class="field"><span>Kill event</span><select id="combatEvent"><option value="">Manual notification anchor</option></select></label>${combatField('combatAnchor','HUD notification time (seconds)',0)}<div class="actions"><button id="combatAnchorNow">Use playhead</button><button id="combatSeedButton">Select target</button><button id="combatCancelSeed">Cancel selection</button></div><p id="combatSeedStatus"></p><div class="actions"><button id="startCombatAnalysis">Analyse target</button><button id="combatRetry">Rerun</button><button id="combatCancelJob">Cancel job</button></div><span id="combatStatus" role="status"></span><label class="field"><span>Analysis history</span><select id="combatJobList"></select></label>${combatField('combatVictim','Confirmed victim nickname','','text')}${combatField('combatFirstVisible','First visible appearance (s)')}${combatField('combatAimStart','Start of aim response (s)')}${combatField('combatFirstShot','First associated shot (s)')}${combatField('combatLethalHit','Lethal hit (s)')}<div class="actions"><button id="combatSaveReview">Save corrections</button><button id="combatAccept">Accept evidence</button><button id="combatReject">Reject result</button></div><div>Response to shot: <output id="combatResponseValue"></output></div><div>Engagement to lethal hit: <output id="combatEngagementValue"></output></div><p id="combatReasons" class="panel-subtitle"></p><button id="combatApplyClipName">Apply naming pattern to current clip</button>`;
document.getElementById('clipInspector').append(combatReview);
function cancelCombatSeed(){combatOverlay?.remove();combatOverlay=null;combatSeedStart=null;}
function selectCombatSeed(){
 if(!currentVideo()||currentVideo().missing)return;cancelCombatSeed();stopNavigationHolds();player.pause();
 const source=currentVideo();combatSeedSource=source.id;
 combatOverlay=document.createElement('div');combatOverlay.id='combatSeedLayer';combatOverlay.tabIndex=0;combatOverlay.setAttribute('role','dialog');combatOverlay.setAttribute('aria-label','Drag a rectangle around target; Escape cancels');
 document.querySelector('.viewer').append(combatOverlay);
 function coordinates(event){const r=player.getBoundingClientRect(),ratio=Math.min(r.width/source.width,r.height/source.height),width=source.width*ratio,height=source.height*ratio;return [Math.max(0,Math.min(source.width,(event.clientX-r.left-(r.width-width)/2)/ratio)),Math.max(0,Math.min(source.height,(event.clientY-r.top-(r.height-height)/2)/ratio))];}
 combatOverlay.onpointerdown=event=>{if(event.button!==0)return;event.preventDefault();event.stopPropagation();combatSeedStart=coordinates(event);combatOverlay.setPointerCapture(event.pointerId);};
 combatOverlay.onpointermove=event=>{if(!combatSeedStart)return;event.preventDefault();event.stopPropagation();const end=coordinates(event);combatOverlay.textContent=`Target: ${Math.round(Math.abs(end[0]-combatSeedStart[0]))} × ${Math.round(Math.abs(end[1]-combatSeedStart[1]))} source pixels`;};
 combatOverlay.onpointerup=event=>{event.preventDefault();event.stopPropagation();if(!combatSeedStart)return;const end=coordinates(event),box=[Math.min(end[0],combatSeedStart[0]),Math.min(end[1],combatSeedStart[1]),Math.abs(end[0]-combatSeedStart[0]),Math.abs(end[1]-combatSeedStart[1])].map(Math.round);combatSeedStart=null;if(box[2]<4||box[3]<4){document.getElementById('combatSeedStatus').textContent='Select a larger target box.';return;}combatSeed={time_seconds:player.currentTime,box,confirmed:true};document.getElementById('combatSeedStatus').textContent=`Target selected at ${formatClipTime(combatSeed.time_seconds)}`;};
 combatOverlay.oncontextmenu=event=>event.preventDefault();combatOverlay.onpointercancel=()=>combatSeedStart=null;
 combatOverlay.onkeydown=event=>{event.stopPropagation();if(event.key==='Escape')cancelCombatSeed();};combatOverlay.focus();
}
document.getElementById('combatSeedButton').onclick=selectCombatSeed;document.getElementById('combatCancelSeed').onclick=cancelCombatSeed;
document.addEventListener('keydown',event=>{if(!combatOverlay)return;if(event.key==='Escape'){event.preventDefault();event.stopImmediatePropagation();cancelCombatSeed();return;}if(event.target.closest?.('#combatSeedLayer')&&event.key!=='Tab'){event.preventDefault();event.stopImmediatePropagation();}},true);
document.getElementById('combatAnchorNow').onclick=()=>document.getElementById('combatAnchor').value=player.currentTime;
document.getElementById('combatEvent').onchange=event=>{const match=timelineEvents.find(e=>String(e.id)===event.target.value);if(match)document.getElementById('combatAnchor').value=match.timestamp;};
async function refreshCombatJobs(){
 const requestedSource=currentVideo()?.id,requestId=++combatJobRequest;const jobs=(await combatRequest('/api/combat/jobs')).jobs;if(requestId!==combatJobRequest||requestedSource!==currentVideo()?.id)return;combatJobs=jobs;
 const select=document.getElementById('combatJobList'),source=currentVideo();const own=combatJobs.filter(job=>job.video_id===source?.id);
 select.innerHTML='<option value="">Select analysis</option>'+own.map(job=>`<option value="${job.id}">${escapeHtml(job.state)} · ${formatClipTime(job.request.anchor_seconds)}${job.stale?' · stale':''}</option>`).join('');
 if(combatCurrentJob){const updated=own.find(j=>j.id===combatCurrentJob.id);if(updated){combatCurrentJob=updated;select.value=updated.id;renderCombatResult(false);}}
}
function renderCombatResult(fill){
 const job=combatCurrentJob,review=job?.review||{},corrections=review.corrections||{};
 document.getElementById('combatStatus').textContent=job?`${job.state}${job.stale?' · stale: source/settings/event changed':''}${job.error?' · '+job.error:''}`:'';
 if(fill)for(const [id,key] of [['combatVictim','victim_name'],['combatFirstVisible','first_visible_seconds'],['combatFirstShot','first_shot_seconds'],['combatLethalHit','lethal_hit_seconds'],['combatAimStart','aim_start_seconds']])document.getElementById(id).value=corrections[key]??'';
 for(const [id,key] of [['combatResponseValue','visual_response_to_shot'],['combatEngagementValue','engagement_to_lethal_hit']]){
  const metric=!job?.stale&&review.state!=='rejected'?review.metrics?.[key]:null;document.getElementById(id).textContent=metric&&Number.isFinite(metric.seconds)?`${(metric.seconds*1000).toFixed(0)} ms · ${metric.basis} · ${metric.confidence}`:'';
 }
 document.getElementById('combatReasons').textContent=job?.result?.unavailable?.join(' ')||'';
 const busy=['queued','running'].includes(job?.state);document.getElementById('combatCancelJob').disabled=!busy;document.getElementById('combatRetry').disabled=!job||busy;
 if(document.getElementById('combatTrackOverlay'))renderCombatTrack();
}
document.getElementById('combatJobList').onchange=event=>{combatCurrentJob=combatJobs.find(job=>job.id===event.target.value&&job.video_id===currentVideo()?.id)||null;renderCombatResult(true);};
async function enqueueCombat(rerun=false){try{
 const video=currentVideo();if(!video)throw new Error('Choose a source video.');
 if(!combatSeed||combatSeedSource!==video.id)throw new Error('Select a clear target box first.');
 const request={video_id:video.id,anchor_seconds:Number(document.getElementById('combatAnchor').value),seed:combatSeed};const event=document.getElementById('combatEvent').value;if(event)request.event_id=Number(event);
 if(rerun&&combatCurrentJob)request.rerun_job_id=combatCurrentJob.id;cancelCombatSeed();
 const queued=await combatRequest('/api/combat/jobs','POST',request);if(currentVideo()?.id!==request.video_id)return;combatCurrentJob=queued;renderCombatResult(true);await refreshCombatJobs();
}catch(e){document.getElementById('combatStatus').textContent=e.message;}}
document.getElementById('startCombatAnalysis').onclick=()=>enqueueCombat();document.getElementById('combatRetry').onclick=()=>enqueueCombat(true);
document.getElementById('combatCancelJob').onclick=async()=>{try{if(combatCurrentJob){const id=combatCurrentJob.id,source=combatCurrentJob.video_id;const cancelled=await combatRequest(`/api/combat/jobs/${id}/cancel`,'POST');if(currentVideo()?.id!==source||combatCurrentJob?.id!==id)return;combatCurrentJob=cancelled;renderCombatResult(false);}}catch(e){document.getElementById('combatStatus').textContent=e.message;}};
async function saveCombatReview(state){try{
 if(!combatCurrentJob)throw new Error('Choose a completed analysis.');const corrections={victim_name:document.getElementById('combatVictim').value.trim()};
 for(const [id,key] of [['combatFirstVisible','first_visible_seconds'],['combatFirstShot','first_shot_seconds'],['combatLethalHit','lethal_hit_seconds'],['combatAimStart','aim_start_seconds']]){const value=document.getElementById(id).value;corrections[key]=value===''?null:Number(value);}
 const jobId=combatCurrentJob.id,source=combatCurrentJob.video_id;
 const reviewed=await combatRequest(`/api/combat/jobs/${jobId}/review`,'POST',{state,corrections});if(currentVideo()?.id!==source||combatCurrentJob?.id!==jobId)return;combatCurrentJob=reviewed;renderCombatResult(true);
}catch(e){document.getElementById('combatStatus').textContent=e.message;}}
document.getElementById('combatSaveReview').onclick=()=>saveCombatReview('proposed');document.getElementById('combatAccept').onclick=()=>saveCombatReview('accepted');document.getElementById('combatReject').onclick=()=>saveCombatReview('rejected');
document.getElementById('combatApplyClipName').onclick=async()=>{try{
 const clip=activeItem();if(!clip)throw new Error('Select a clip.');if(combatCurrentJob?.review?.state!=='accepted'||combatCurrentJob.stale)throw new Error('Accept current, valid victim evidence first.');
 const result=await combatRequest(`/api/highlights/${clip.id}/apply-name`,'POST',{});if(activeItem()?.id!==clip.id)return;category.value=result.category;await loadData();
}catch(e){document.getElementById('combatStatus').textContent=e.message;}};
const editorBeforeCombat=renderEditor;
async function refreshCombatEvents(){
 const source=currentVideo()?.id;if(!source)return;const events=await combatRequest(`/api/videos/${source}/events`);if(source!==currentVideo()?.id)return;
 const select=document.getElementById('combatEvent'),selected=select.value;select.innerHTML='<option value="">Manual notification anchor</option>'+events.filter(e=>String(e.event_type).toLowerCase()==='kill'&&e.id).map(e=>`<option value="${e.id}" data-time="${e.timestamp}">Kill · ${formatClipTime(e.timestamp)}</option>`).join('');select.value=selected;if(!select.value)select.value='';
}
document.getElementById('combatEvent').onchange=event=>{const time=event.target.selectedOptions[0]?.dataset.time;if(time!==undefined)document.getElementById('combatAnchor').value=time;};
renderEditor=function(...args){editorBeforeCombat(...args);if(combatReviewSource!==currentVideo()?.id){cancelCombatSeed();combatSeed=null;combatSeedSource=null;combatCurrentJob=null;combatReviewSource=currentVideo()?.id;document.getElementById('combatJobList').innerHTML='<option value="">Select analysis</option>';document.getElementById('combatEvent').innerHTML='<option value="">Manual notification anchor</option>';document.getElementById('combatAnchor').value=activeItem()?.start??0;renderCombatResult(true);if(combatReview.open){refreshCombatEvents().catch(()=>{});refreshCombatJobs().catch(()=>{});}}combatReview.hidden=desktopWorkspace!=='review'||!currentVideo();};
combatReview.addEventListener('toggle',()=>{if(combatReview.open){refreshCombatEvents().catch(e=>document.getElementById('combatStatus').textContent=e.message);refreshCombatJobs().catch(e=>document.getElementById('combatStatus').textContent=e.message);}});
const workspaceBeforeCombat=setWorkspace;setWorkspace=function(...args){cancelCombatSeed();const result=workspaceBeforeCombat(...args);if(document.getElementById('combatTrackOverlay'))renderCombatTrack();return result;};
setInterval(()=>{if(desktopWorkspace==='review'&&combatReview.open&&(['queued','running'].includes(combatCurrentJob?.state)||combatJobs.some(job=>['queued','running'].includes(job.state))))refreshCombatJobs().catch(()=>{});},1500);
renderCombatResult(true);

const combatTrackOverlay=document.createElement('div');combatTrackOverlay.id='combatTrackOverlay';combatTrackOverlay.hidden=true;document.querySelector('.viewer').append(combatTrackOverlay);
function renderCombatTrack(){
 const job=combatCurrentJob,video=currentVideo(),track=job?.result?.track;
 if(desktopWorkspace!=='review'||job?.stale||job?.review?.state==='rejected'||job?.video_id!==video?.id||!track?.length){combatTrackOverlay.hidden=true;return;}
 const point=track.reduce((best,p)=>Math.abs(p.time_seconds-player.currentTime)<Math.abs(best.time_seconds-player.currentTime)?p:best,track[0]);
 if(Math.abs(point.time_seconds-player.currentTime)>Math.max(frameStep()*1.5,.02)){combatTrackOverlay.hidden=true;return;}
 const r=player.getBoundingClientRect(),viewer=document.querySelector('.viewer').getBoundingClientRect(),scale=Math.min(r.width/video.width,r.height/video.height),[x,y,w,h]=point.box;
 Object.assign(combatTrackOverlay.style,{left:`${r.left-viewer.left+(r.width-video.width*scale)/2+x*scale}px`,top:`${r.top-viewer.top+(r.height-video.height*scale)/2+y*scale}px`,width:`${w*scale}px`,height:`${h*scale}px`});
 combatTrackOverlay.textContent=job.review?.state==='accepted'?job.review.corrections.victim_name||'Confirmed target':'Target candidate';combatTrackOverlay.hidden=false;
}
player.addEventListener('timeupdate',renderCombatTrack);window.addEventListener('resize',renderCombatTrack);
