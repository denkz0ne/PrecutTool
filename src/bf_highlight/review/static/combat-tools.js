/* Optional local analysis. Unknown response times remain empty, never zero. */
let combatSettings=null,combatJobs=[],combatCurrentJob=null,combatSeed=null,combatSeedStart=null,combatSeedSource=null,combatOverlay=null,combatReviewSource=null,combatJobRequest=0,combatSetupTimer=null;
settingsCategories.push(['combat','Combat analysis']);
async function combatRequest(url,method='GET',body){
 const response=await fetch(url,{method,headers:body?{'Content-Type':'application/json'}:undefined,body:body?JSON.stringify(body):undefined});const result=await response.json();
 if(!response.ok)throw new Error(typeof result.detail==='string'?result.detail:'Combat request failed');return result;
}
function combatField(id,label,value='',type='number'){
 return `<label class="field"><span>${label}</span><input id="${id}" type="${type}" ${type==='number'?'step="any" min="0"':''} value="${escapeHtml(String(value??''))}"></label>`;
}
function combatSelect(id,label,values,current){return `<label class="field"><span>${label}</span><select id="${id}">${values.map(([value,text])=>`<option value="${value}" ${value===current?'selected':''}>${text}</option>`).join('')}</select></label>`;}
function combatEffectiveValue(job,key){
 const corrections=job?.review?.corrections||{};
 return Object.prototype.hasOwnProperty.call(corrections,key)?corrections[key]:job?.result?.[key]??null;
}
function combatChangedCorrections(job,fields){
 const corrections={};
 for(const [key,text] of Object.entries(fields)){
  const value=key==='victim_name'?(text.trim()||null):(text===''?null:Number(text));
  if(value!==combatEffectiveValue(job,key))corrections[key]=value;
 }
 return corrections;
}
function combatHudPreset(){
 return {ammo_region:[.89,.96,.09,.035],killfeed_roi:[0,.20,.25,.09],local_kill_region:[.745,.245,.125,.075],hit_marker_region:[.485,.475,.03,.04],hit_marker_color_bgr:[85,80,195],hit_marker_color_tolerance:35,hit_marker_min_pixels:5,killfeed_calibrated:false};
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
  section.innerHTML=`<h3>Local combat analysis</h3><p class="panel-subtitle">Optional automatic SAM2 tracking and calibrated gameplay evidence. Measurements describe observable actions. Unknown or ambiguous timings and identities stay empty. Install the optional runtime and model explicitly before selecting SAM2.</p><label><input type="checkbox" id="combatEnabled" ${combatSettings.enabled?'checked':''}> Enable advanced combat analysis</label><label><input type="checkbox" id="combatAuto" ${combatSettings.auto_after_basic?'checked':''}> Analyse Kill events after a successful basic scan</label>${combatSelect('combatBackend','Tracking backend',[['opencv_template','Manual template fallback'],['sam2','Automatic SAM2']],combatSettings.backend)}${combatField('combatRuntime','Optional Python executable',combatSettings.runtime_python,'text')}${combatField('combatModel','SAM2 model file',combatSettings.model_path,'text')}${combatSelect('combatDevice','Device',[['auto','Automatic'],['cuda','NVIDIA GPU (CUDA)'],['cpu','CPU']],combatSettings.device)}${combatSelect('combatQuality','Quality',[['fast','Fast'],['balanced','Balanced'],['detailed','Detailed']],combatSettings.quality)}${combatField('combatLookback','Look back (seconds)',combatSettings.lookback_seconds)}${combatField('combatPost','After notification (seconds)',combatSettings.post_anchor_seconds)}${combatField('combatThreshold','Minimum track confidence',combatSettings.minimum_track_confidence)}${combatField('combatCandidate','Minimum target candidate score',combatSettings.minimum_candidate_score)}${combatField('combatCache','Frame cache limit (MB)',combatSettings.cache_budget_mb)}${combatField('combatTimeout','Analysis time limit (seconds)',combatSettings.timeout_seconds)}${combatField('combatPlayer','Your player nickname',combatSettings.player_name,'text')}${combatField('combatAliases','Player aliases (comma separated)',(combatSettings.player_aliases||[]).join(', '),'text')}${combatField('combatFeedRoi','Killfeed region: x,y,width,height (0–1)',combatSettings.killfeed_roi?.join(',')||'','text')}<label><input type="checkbox" id="combatCalibrated" ${combatSettings.killfeed_calibrated?'checked':''}> This killfeed region and player identity are calibrated</label>${combatField('combatAmmoRoi','Ammo region: x,y,width,height (0–1)',combatSettings.ammo_region?.join(',')||'','text')}${combatField('combatMuzzleRoi','Muzzle evidence region: x,y,width,height (0–1)',combatSettings.muzzle_region?.join(',')||'','text')}${combatField('combatOcrConfidence','Minimum OCR confidence',combatSettings.ocr_min_confidence)}${combatField('combatFontAtlas','Optional Minecraft Java client JAR or pixel-font atlas PNG',combatSettings.font_atlas_path||'','text')}${combatField('combatFontIou','Minimum glyph overlap',combatSettings.font_min_iou)}${combatField('combatFontMargin','Minimum glyph separation',combatSettings.font_min_margin)}${combatField('combatConsensus','Matching feed observations required',combatSettings.feed_consensus_frames)}<p id="combatCapabilityStatus" class="panel-subtitle"></p><div class="actions"><button id="saveCombatSettings">Save analysis settings</button><button id="combatProbe">Check runtime and model</button><button id="resetCombatSettings">Reset defaults</button></div><span id="combatSettingsStatus" role="status"></span>`;
  const describeCapabilities=cap=>{document.getElementById('combatCapabilityStatus').textContent=cap.sam2?.available?`SAM2 runtime ready · device ${cap.sam2.device||'available'} · calibrated OCR ${cap.killfeed_ocr?.available?'ready':'unavailable'}`:cap.sam2?.reason||'Optional SAM2 runtime unavailable';};describeCapabilities(data.capabilities);
  document.getElementById('combatCapabilityStatus').insertAdjacentHTML('beforebegin',`<details><summary>Damage and timing calibration</summary><p class="panel-subtitle">Damage evidence requires a verified hit marker color and region. Leave unavailable calibration empty.</p>${combatField('combatHitRoi','Hit marker region: x,y,width,height (0–1)',combatSettings.hit_marker_region?.join(',')||'','text')}${combatField('combatHitColor','Hit marker color: blue,green,red (0–255)',combatSettings.hit_marker_color_bgr?.join(',')||'','text')}${combatField('combatHitTolerance','Hit color tolerance',combatSettings.hit_marker_color_tolerance)}${combatField('combatHitPixels','Matching hit pixels required',combatSettings.hit_marker_min_pixels)}${combatField('combatFeedFps','Killfeed samples per second',combatSettings.feed_sample_fps)}${combatField('combatOcrThreads','OCR worker threads',combatSettings.ocr_threads)}${combatField('combatCollapseHeight','Terminal height ratio',combatSettings.collapse_height_ratio)}${combatField('combatCollapseWidth','Terminal width ratio',combatSettings.collapse_width_ratio)}${combatField('combatCollapseFrames','Terminal observations required',combatSettings.collapse_persistence_frames)}</details>`);
  document.getElementById('combatProbe').parentElement.insertAdjacentHTML('beforeend','<button id="combatSetupStart">Install optional AI runtime and model (~3 GB)</button><button id="combatSetupCancel" disabled>Cancel setup</button>');
  document.getElementById('combatProbe').parentElement.insertAdjacentHTML('beforeend','<button id="combatHudPreset">BlockFront HUD preset (review calibration)</button>');
  document.getElementById('combatCapabilityStatus').insertAdjacentHTML('beforebegin',`<label><input type="checkbox" id="combatCompactFeed" ${combatSettings.owner_feed_compact?'checked':''}> Calibrated local player feed uses icon + victim without player nickname</label>${combatField('combatLocalKillRoi','Local Kill notification region: x,y,width,height (0–1)',combatSettings.local_kill_region?.join(',')||'','text')}${combatField('combatAmmoFps','Ammo OCR samples per second',combatSettings.ammo_sample_fps)}`);
  document.getElementById('combatSettingsStatus').insertAdjacentHTML('afterend','<p id="combatSetupStatus" role="status"></p>');
  document.getElementById('combatHudPreset').onclick=()=>{const preset=combatHudPreset();for(const [key,id] of [['ammo_region','combatAmmoRoi'],['killfeed_roi','combatFeedRoi'],['local_kill_region','combatLocalKillRoi'],['hit_marker_region','combatHitRoi'],['hit_marker_color_bgr','combatHitColor'],['hit_marker_color_tolerance','combatHitTolerance'],['hit_marker_min_pixels','combatHitPixels']])document.getElementById(id).value=Array.isArray(preset[key])?preset[key].join(','):preset[key];document.getElementById('combatCalibrated').checked=false;document.getElementById('combatSettingsStatus').textContent='HUD preset filled. Review regions against your recording, enter your player aliases and confirm calibration before saving.';};
  const updateSetup=async()=>{try{const status=await combatRequest('/api/combat/setup'),field=document.getElementById('combatSetupStatus');if(!field)return;field.textContent=`Setup: ${status.state}${status.phase?' · '+status.phase:''}${status.error?' · '+status.error:''}`;const active=['running','verifying'].includes(status.state);document.getElementById('combatSetupStart').disabled=active;document.getElementById('combatSetupCancel').disabled=!active;if(!active&&combatSetupTimer){clearInterval(combatSetupTimer);combatSetupTimer=null;}if(status.state==='completed'){const current=(await combatRequest('/api/combat/settings')).settings;combatSettings=current;document.getElementById('combatRuntime').value=current.runtime_python;document.getElementById('combatModel').value=current.model_path;}}catch(e){const field=document.getElementById('combatSetupStatus');if(field)field.textContent=e.message;}};
  document.getElementById('combatSetupStart').onclick=async()=>{try{await combatRequest('/api/combat/setup','POST');if(!combatSetupTimer)combatSetupTimer=setInterval(updateSetup,1500);await updateSetup();}catch(e){document.getElementById('combatSetupStatus').textContent=e.message;}};
  document.getElementById('combatSetupCancel').onclick=async()=>{try{await combatRequest('/api/combat/setup/cancel','POST');await updateSetup();}catch(e){document.getElementById('combatSetupStatus').textContent=e.message;}};updateSetup();
  document.getElementById('saveCombatSettings').onclick=async()=>{try{
   const value=id=>document.getElementById(id).value,region=id=>value(id).trim()?value(id).split(',').map(v=>Number(v.trim())):null;
   const settings={enabled:document.getElementById('combatEnabled').checked,auto_after_basic:document.getElementById('combatAuto').checked,backend:value('combatBackend'),runtime_python:value('combatRuntime').trim(),model_path:value('combatModel').trim(),device:value('combatDevice'),quality:value('combatQuality'),lookback_seconds:Number(value('combatLookback')),post_anchor_seconds:Number(value('combatPost')),minimum_track_confidence:Number(value('combatThreshold')),minimum_candidate_score:Number(value('combatCandidate')),cache_budget_mb:Number(value('combatCache')),timeout_seconds:Number(value('combatTimeout')),player_name:value('combatPlayer').trim(),player_aliases:value('combatAliases').split(',').map(v=>v.trim()).filter(Boolean),killfeed_roi:region('combatFeedRoi'),killfeed_calibrated:document.getElementById('combatCalibrated').checked,ammo_region:region('combatAmmoRoi'),muzzle_region:region('combatMuzzleRoi'),ocr_min_confidence:Number(value('combatOcrConfidence')),font_atlas_path:value('combatFontAtlas').trim(),font_min_iou:Number(value('combatFontIou')),font_min_margin:Number(value('combatFontMargin')),feed_consensus_frames:Number(value('combatConsensus'))};
   Object.assign(settings,{hit_marker_region:region('combatHitRoi'),hit_marker_color_bgr:region('combatHitColor'),hit_marker_color_tolerance:Number(value('combatHitTolerance')),hit_marker_min_pixels:Number(value('combatHitPixels')),feed_sample_fps:Number(value('combatFeedFps')),ocr_threads:Number(value('combatOcrThreads')),collapse_height_ratio:Number(value('combatCollapseHeight')),collapse_width_ratio:Number(value('combatCollapseWidth')),collapse_persistence_frames:Number(value('combatCollapseFrames'))});
   Object.assign(settings,{owner_feed_compact:document.getElementById('combatCompactFeed').checked,local_kill_region:region('combatLocalKillRoi'),ammo_sample_fps:Number(value('combatAmmoFps'))});
   combatSettings=(await combatRequest('/api/combat/settings','POST',{settings})).settings;document.getElementById('combatSettingsStatus').textContent='Analysis settings saved';
  }catch(e){document.getElementById('combatSettingsStatus').textContent=e.message;}};
  document.getElementById('combatBackend').onchange=event=>{if(event.target.value==='sam2'&&Number(document.getElementById('combatCache').value)<512){document.getElementById('combatCache').value=512;document.getElementById('combatSettingsStatus').textContent='SAM2 frame cache suggested: 512 MB for the default balanced window.';}};
  document.getElementById('combatProbe').onclick=async()=>{try{document.getElementById('combatCapabilityStatus').textContent='Checking saved runtime and model…';describeCapabilities(await combatRequest('/api/combat/capabilities','POST'));}catch(e){document.getElementById('combatCapabilityStatus').textContent=e.message;}};
  document.getElementById('resetCombatSettings').onclick=async()=>{try{await combatRequest('/api/combat/settings','POST',{settings:data.defaults});section.dataset.ready='';renderSettingsView();}catch(e){document.getElementById('combatSettingsStatus').textContent=e.message;}};
 }).catch(e=>{section.innerHTML='';section.textContent=e.message;section.dataset.ready='';});
};
const combatReview=document.createElement('details');combatReview.id='combatReview';combatReview.className='settings-section combat-review';
combatReview.innerHTML=`<summary>Target & response analysis (experimental)</summary><p class="panel-subtitle">Choose a clear pre-kill frame and drag a target box. Tracking alone cannot establish first appearance or victim identity. Confirm anchors manually; leave unknown fields empty.</p><label class="field"><span>Kill event</span><select id="combatEvent"><option value="">Manual notification anchor</option></select></label>${combatField('combatAnchor','HUD notification time (seconds)',0)}<div class="actions"><button id="combatAnchorNow">Use playhead</button><button id="combatSeedButton">Select target</button><button id="combatCancelSeed">Cancel selection</button></div><p id="combatSeedStatus"></p><div class="actions"><button id="startCombatAnalysis">Analyse target</button><button id="combatRetry">Rerun</button><button id="combatCancelJob">Cancel job</button></div><span id="combatStatus" role="status"></span><label class="field"><span>Analysis history</span><select id="combatJobList"></select></label>${combatField('combatVictim','Confirmed victim nickname','','text')}${combatField('combatFirstVisible','First visible appearance (s)')}${combatField('combatAimStart','Start of aim response (s)')}${combatField('combatFirstShot','First associated shot (s)')}${combatField('combatLethalHit','Lethal hit (s)')}<div class="actions"><button id="combatSaveReview">Save corrections</button><button id="combatAccept">Accept evidence</button><button id="combatReject">Reject result</button></div><div>Response to shot: <output id="combatResponseValue"></output></div><div>Engagement to lethal hit: <output id="combatEngagementValue"></output></div><p id="combatReasons" class="panel-subtitle"></p><button id="combatApplyClipName">Apply naming pattern to current clip</button>`;
document.getElementById('clipInspector').append(combatReview);
document.getElementById('combatStatus').insertAdjacentHTML('afterend',
 '<div id="combatProgressPanel" hidden><progress id="combatProgress" max="100" aria-label="Estimated analysis progress"></progress><small id="combatProgressDetail"></small></div>');
combatReview.querySelector('summary').textContent='Target & response analysis';
combatReview.querySelector('.panel-subtitle').textContent='SAM2 can propose a target automatically. A manual target box remains available. Review source evidence and correct individual anchors or identities; unknown fields stay empty.';
const combatBatchButton=document.createElement('button');combatBatchButton.id='combatBatchVideo';combatBatchButton.textContent='Analyse all Kill events in this source';document.getElementById('startCombatAnalysis').parentElement.append(combatBatchButton);
combatBatchButton.onclick=async()=>{try{const source=currentVideo()?.id;if(!source)throw new Error('Choose a source video.');const result=await combatRequest('/api/combat/batches','POST',{video_ids:[source]});if(currentVideo()?.id!==source)return;showSubmittedCombatJobs(result.jobs);await refreshCombatJobs();}catch(e){document.getElementById('combatStatus').textContent=e.message;}};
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
document.getElementById('combatAnchorNow').onclick=()=>{document.getElementById('combatAnchor').value=player.currentTime;document.getElementById('combatEvent').value='';};
document.getElementById('combatAnchor').oninput=()=>{document.getElementById('combatEvent').value='';};
document.getElementById('combatEvent').onchange=event=>{const match=timelineEvents.find(e=>String(e.id)===event.target.value);if(match)document.getElementById('combatAnchor').value=match.timestamp;};
const combatPhases = {
 prepare: 'Starting analysis',
 evidence: 'Reading the HUD and killfeed',
 decode: 'Decoding video frames',
 load_model: 'Loading the SAM2 model',
 track: 'Tracking the target',
 refine: 'Checking the target at full frame rate',
 verify: 'Verifying the result',
 complete: 'Saving the result',
};
function renderCombatProgress(job) {
 const panel = document.getElementById('combatProgressPanel');
 const bar = document.getElementById('combatProgress');
 const detail = document.getElementById('combatProgressDetail');
 panel.hidden = !['queued', 'running', 'completed'].includes(job?.state);
 if (panel.hidden) return;
 const elapsed = Number.isFinite(job.started_at)
  ? Math.max(0, (job.finished_at ?? Date.now() / 1000) - job.started_at) : null;
 if (job.state === 'queued') {
  bar.removeAttribute('value');
  detail.textContent = 'Waiting for the analysis worker';
  return;
 }
 const percent = job.state === 'completed' ? 100 : Math.min(99, Math.round(job.progress * 100));
 if (Number.isFinite(percent) && (job.state === 'completed' || job.settings?.backend === 'sam2')) bar.value = percent;
 else bar.removeAttribute('value');
 const parts = [job.state === 'completed' ? 'Analysis finished' : combatPhases[job.phase] || 'Analysing'];
 if (bar.hasAttribute('value') && job.state === 'running') parts.push(`~${percent}%`);
 if (elapsed !== null) parts.push(`${formatShortTime(elapsed)} elapsed`);
 if (job.state === 'running' && elapsed !== null && job.settings?.backend === 'sam2') {
  const comparable = combatJobs.filter(other =>
   other.state === 'completed' && !other.stale && other.video_id === job.video_id
   && ['backend', 'quality', 'device', 'lookback_seconds', 'post_anchor_seconds'].every(key => other.settings?.[key] === job.settings[key])
   && Number.isFinite(other.finished_at) && Number.isFinite(other.started_at) && other.finished_at > other.started_at
  ).slice(0, 5).map(other => other.finished_at - other.started_at).sort((a, b) => a - b);
  const estimate = comparable[Math.floor(comparable.length / 2)];
  if (estimate > elapsed + 5) parts.push(`~${formatShortTime(estimate - elapsed)} left`);
 }
 detail.textContent = parts.join(' · ');
}
function showSubmittedCombatJobs(jobs) {
 const own = jobs.filter(job => job.video_id === currentVideo()?.id);
 const job = own.find(item => item.state === 'running') || own.find(item => item.state === 'queued') || own[0];
 if (!job) return;
 combatCurrentJob = job;
 renderCombatResult(true);
}
async function refreshCombatJobs(){
 const requestedSource=currentVideo()?.id,requestId=++combatJobRequest;const jobs=(await combatRequest('/api/combat/jobs')).jobs;if(requestId!==combatJobRequest||requestedSource!==currentVideo()?.id)return;combatJobs=jobs;
 const select=document.getElementById('combatJobList'),source=currentVideo();const own=combatJobs.filter(job=>job.video_id===source?.id);
 select.innerHTML='<option value="">Select analysis</option>'+own.map(job=>`<option value="${job.id}">${escapeHtml(job.state)} · ${formatClipTime(job.request.anchor_seconds)}${job.stale?' · stale':''}</option>`).join('');
 const updated = combatCurrentJob
  ? own.find(job => job.id === combatCurrentJob.id)
  : own.find(job => job.state === 'running') || own.find(job => job.state === 'queued');
 if (updated) {
  const fill = !combatCurrentJob || (!combatCurrentJob.result && Boolean(updated.result));
  combatCurrentJob = updated;
  select.value = updated.id;
  renderCombatResult(fill);
 }
}
function renderCombatResult(fill){
 const job=combatCurrentJob,review=job?.review||{},corrections=review.corrections||{};
 renderCombatProgress(job);
 document.getElementById('combatStatus').textContent=job?`${job.state}${job.stale?' · stale: source/settings/event changed':''}${job.error?' · '+job.error:''}`:'';
 if(fill)for(const [id,key] of [['combatVictim','victim_name'],['combatFirstVisible','first_visible_seconds'],['combatFirstShot','first_shot_seconds'],['combatLethalHit','lethal_hit_seconds'],['combatAimStart','aim_start_seconds']])document.getElementById(id).value=combatEffectiveValue(job,key)??'';
 for(const [id,key] of [['combatResponseValue','visual_response_to_shot'],['combatEngagementValue','engagement_to_lethal_hit']]){
  const metric=!job?.stale&&review.state!=='rejected'?(review.metrics??job?.result?.metrics)?.[key]:null;document.getElementById(id).textContent=metric&&Number.isFinite(metric.seconds)?`${(metric.seconds*1000).toFixed(0)} ms · ${metric.basis} · ${metric.confidence}${review.state==='accepted'?'':' · proposal'}`:'';
 }
 document.getElementById('combatReasons').textContent=job?.result?.unavailable?.join(' ')||'';
 const busy=['queued','running'].includes(job?.state);document.getElementById('combatCancelJob').disabled=!busy;document.getElementById('combatRetry').disabled=!job||busy;
 for(const id of ['combatVictim','combatFirstVisible','combatFirstShot','combatLethalHit','combatAimStart','combatSaveReview','combatAccept','combatReject'])document.getElementById(id).disabled=busy;
 if(document.getElementById('combatTrackOverlay'))renderCombatTrack();
 renderCombatAnchors();
}
document.getElementById('combatJobList').onchange=event=>{combatCurrentJob=combatJobs.find(job=>job.id===event.target.value&&job.video_id===currentVideo()?.id)||null;renderCombatResult(true);};
async function enqueueCombat(rerun=false){try{
 const video=currentVideo();if(!video)throw new Error('Choose a source video.');
 combatSettings=(await combatRequest('/api/combat/settings')).settings;if(currentVideo()?.id!==video.id)return;
 const seed=combatSeedSource===video.id?combatSeed:(rerun?combatCurrentJob?.request?.seed:null);
 if(!seed&&combatSettings.backend!=='sam2')throw new Error('Select a clear target box first, or choose the optional SAM2 backend in Settings.');
 const request={video_id:video.id,anchor_seconds:Number(document.getElementById('combatAnchor').value),seed:seed||null};const event=document.getElementById('combatEvent').value;if(event)request.event_id=Number(event);
 if(rerun&&combatCurrentJob)request.rerun_job_id=combatCurrentJob.id;cancelCombatSeed();
 const queued=await combatRequest('/api/combat/jobs','POST',request);if(currentVideo()?.id!==request.video_id)return;combatCurrentJob=queued;renderCombatResult(true);await refreshCombatJobs();
}catch(e){document.getElementById('combatStatus').textContent=e.message;}}
document.getElementById('startCombatAnalysis').onclick=()=>enqueueCombat();document.getElementById('combatRetry').onclick=()=>enqueueCombat(true);
document.getElementById('combatCancelJob').onclick=async()=>{try{if(combatCurrentJob){const id=combatCurrentJob.id,source=combatCurrentJob.video_id;const cancelled=await combatRequest(`/api/combat/jobs/${id}/cancel`,'POST');if(currentVideo()?.id!==source||combatCurrentJob?.id!==id)return;combatCurrentJob=cancelled;renderCombatResult(false);}}catch(e){document.getElementById('combatStatus').textContent=e.message;}};
async function saveCombatReview(state){try{
 if(!combatCurrentJob)throw new Error('Choose a completed analysis.');const fields={victim_name:document.getElementById('combatVictim').value};
 for(const [id,key] of [['combatFirstVisible','first_visible_seconds'],['combatFirstShot','first_shot_seconds'],['combatLethalHit','lethal_hit_seconds'],['combatAimStart','aim_start_seconds']])fields[key]=document.getElementById(id).value;
 const corrections=combatChangedCorrections(combatCurrentJob,fields);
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
setInterval(()=>{if (desktopWorkspace === 'review' && combatReview.open && [combatCurrentJob, ...combatJobs].some(job => job?.video_id === currentVideo()?.id && ['queued','running'].includes(job?.state))) {
 renderCombatProgress(combatCurrentJob);
 refreshCombatJobs().catch(()=>{});
}},1500);
renderCombatResult(true);

const combatTrackOverlay=document.createElement('div');combatTrackOverlay.id='combatTrackOverlay';combatTrackOverlay.hidden=true;previewPicture.append(combatTrackOverlay);
function renderCombatTrack(){
 const job=combatCurrentJob,video=currentVideo(),track=job?.result?.track;
 if(desktopWorkspace!=='review'||job?.stale||job?.review?.state==='rejected'||job?.video_id!==video?.id||!track?.length){combatTrackOverlay.hidden=true;return;}
 const point=track.reduce((best,p)=>Math.abs(p.time_seconds-player.currentTime)<Math.abs(best.time_seconds-player.currentTime)?p:best,track[0]);
 const index=track.indexOf(point),before=index>0?point.time_seconds-track[index-1].time_seconds:0,after=index+1<track.length?track[index+1].time_seconds-point.time_seconds:0,interval=before&&after?Math.min(before,after):0;
 const offset=Math.abs(point.time_seconds-player.currentTime);if(offset>Math.max(frameStep()*1.5,.02,interval/2)){combatTrackOverlay.hidden=true;return;}
 const r=player.getBoundingClientRect(),picture=previewPicture.getBoundingClientRect(),[x,y,w,h]=point.box;
 if(!picture.width||!picture.height){combatTrackOverlay.hidden=true;return;}
 Object.assign(combatTrackOverlay.style,{
   left:100*(r.left-picture.left+x*r.width/video.width)/picture.width+'%',
   top:100*(r.top-picture.top+y*r.height/video.height)/picture.height+'%',
   width:100*w*r.width/video.width/picture.width+'%',
   height:100*h*r.height/video.height/picture.height+'%'
 });
 const label=job.review?.state==='accepted'?combatEffectiveValue(job,'victim_name')||'Confirmed target':'Target candidate';combatTrackOverlay.textContent=label+(interval>frameStep()*1.5?` · sampled ±${(interval*500).toFixed(0)} ms`:'');combatTrackOverlay.hidden=false;
}
player.addEventListener('timeupdate',renderCombatTrack);player.addEventListener('previewgeometrychange',renderCombatTrack);window.addEventListener('resize',renderCombatTrack);

function renderCombatAnchors(){
 const trim=document.getElementById('trim');if(!trim)return;
 trim.querySelectorAll('.combat-anchor').forEach(el=>el.remove());
 const job=combatCurrentJob,source=currentVideo();
 if(desktopWorkspace!=='review'||!source||job?.video_id!==source.id||job.stale||job.review?.state==='rejected')return;
 for(const [field,label] of [['first_visible_seconds','Target visible'],['aim_start_seconds','Aim correction'],['first_shot_seconds','First shot'],['lethal_hit_seconds','Lethal hit']]){
  const seconds=combatEffectiveValue(job,field);if(!Number.isFinite(seconds)||seconds<0||seconds>source.duration)continue;
  const marker=document.createElement('button');marker.className='combat-anchor';marker.dataset.anchor=field;marker.title=`${label} · ${formatClipTime(seconds)} · ${job.review?.state==='accepted'?'accepted':'proposal'}`;marker.setAttribute('aria-label',marker.title);
  marker.style.cssText=`position:absolute;left:${seconds/source.duration*100}%;top:22px;bottom:0;width:3px;padding:0;min-width:0;border:0;border-left:2px dashed #35d3ce;background:transparent;z-index:7;cursor:pointer;`;
  marker.onclick=event=>{event.preventDefault();event.stopPropagation();stopNavigationHolds();player.pause();player.currentTime=seconds;};
  trim.append(marker);
 }
}
const timelineBeforeCombat=renderTimeline;
renderTimeline=function(...args){const result=timelineBeforeCombat(...args);renderCombatAnchors();return result;};
for(const [id,field] of [['combatResponseValue','first_visible_seconds'],['combatEngagementValue','first_shot_seconds']]){
 const output=document.getElementById(id);output.tabIndex=0;output.title='Seek to the start of this interval';
 const seek=()=>{const job=combatCurrentJob,seconds=combatEffectiveValue(job,field);if(job?.video_id===currentVideo()?.id&&!job.stale&&job.review?.state!=='rejected'&&Number.isFinite(seconds)){player.pause();player.currentTime=seconds;}};
 output.onclick=seek;output.onkeydown=event=>{if(event.key==='Enter'){event.preventDefault();seek();}};
}

const contextBeforeCombat=contextCommands;
contextCommands=function(record){
 const actions=contextBeforeCombat(record);
 const source=record.kind==='video'?record.item:record.kind==='clip'?contextSource(record.item):record.video;
 if(!source||!['clip','video','event'].includes(record.kind))return actions;
 const unavailable=source.missing?'Source media missing':record.kind==='event'&&String(record.eventType).toLowerCase()!=='kill'?'Advanced analysis currently supports Kill events':'';
 async function batch(body){
  const result=await combatRequest('/api/combat/batches','POST',body);
  statusLine.textContent=`Advanced analysis: ${result.jobs.length} queued or reused`;
  if(currentVideo()?.id===source.id){combatReview.open=true;showSubmittedCombatJobs(result.jobs);await refreshCombatJobs();}
 }
 const deleteAction = record.kind === 'video' ? actions.splice(-2) : [];
 actions.push(null,contextAction('Analyse target & response',async()=>{
  if(record.kind==='clip'){selectClip(record.item.id);setWorkspace('review');await batch({clip_ids:[record.item.id]});}
  else if(record.kind==='video'){selectVideo(source.source);setWorkspace('review');await batch({video_ids:[source.id]});}
  else {const events=await combatRequest(`/api/videos/${source.id}/events`);const event=events.find(item=>String(item.event_type).toLowerCase()==='kill'&&Math.abs(item.timestamp-record.time)<.0005);if(!event)throw new Error('Source Kill event changed; reload the timeline.');await batch({event_ids:[event.id]});}
 },unavailable));
 if(record.kind==='video'&&selectedDetectionVideos().length>1){const selected=selectedDetectionVideos();actions.push(contextAction(`Analyse selected sources (${selected.length})`,()=>batch({video_ids:selected.map(item=>item.id)}),selected.some(item=>item.missing)?'Selection contains missing media':''));}
 if(record.kind==='clip'&&contextBatchClips().length>1){const selected=contextBatchClips();actions.push(contextAction(`Analyse selected clips (${selected.length})`,()=>batch({clip_ids:selected.map(item=>item.id)})));}
 actions.push(...deleteAction);
 return actions;
};
