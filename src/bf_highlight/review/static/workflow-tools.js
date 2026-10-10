/* Settings inheritance, export presets, and local publishing preparation. */
let workflowData = null, workflowProject = null, workflowLoading = false;
let workflowScope = 'global';
const workflowDrafts=new Map();
function workflowFieldSelector(input){
  if(input.id)return '#'+input.id;
  for(const attribute of ['data-detector','data-roi','data-event-class','data-marker-label'])if(input.hasAttribute(attribute))return `[${attribute}="${input.getAttribute(attribute)}"]`;
  return null;
}
function rememberWorkflowDraft(section){
  if(!section.dataset.draftKey)return;
  if(!section.querySelector('input,textarea,select'))return;
  if(section.dataset.skipDraft){delete section.dataset.skipDraft;return;}
  workflowDrafts.set(section.dataset.draftKey,[...section.querySelectorAll('input,textarea,select')].map(input=>({selector:workflowFieldSelector(input),value:input.value,checked:input.checked})).filter(input=>input.selector));
}
const settingsSearch=document.createElement('input');settingsSearch.type='search';settingsSearch.id='settingsCategorySearch';settingsSearch.placeholder='Search settings…';settingsSearch.setAttribute('aria-label','Find settings category by option');document.getElementById('settingsToolbar').append(settingsSearch);
function filterSettingsCategories(){
  const query=settingsSearch.value.trim().toLowerCase();
  const keywords={scan:'folders scan detection new videos stability renders depth',detector:'profile sampling samples roi score hud ocr confidence event classes pre roll post padding overlap thresholds',matches:'blockfront player uuid api match timestamp padding',naming:'clip title pattern tokens tags date time map',vegas:'canvas width height fps slow motion source frames',exportprofiles:'export vegas installation executable filename pattern markers labels preset canvas fps resolution',appearance:'volume playback interface scale',safety:'backup restore diagnostics migration cache licenses versions',shortcuts:shortcutCommands.map(command=>command[2]).join(' ')};
  for(const button of document.querySelectorAll('[data-settings-category]'))button.hidden=Boolean(query)&&!`${button.textContent} ${keywords[button.dataset.settingsCategory]||''}`.toLowerCase().includes(query);
}
settingsSearch.oninput=filterSettingsCategories;
settingsCategories.splice(1, 0, ['detector','Detector profile']);
settingsCategories.splice(5, 0, ['exportprofiles','Export profiles']);
async function refreshWorkflowPreferences() {
  if (workflowLoading || !activeProjectId) return;
  const projectId = activeProjectId; workflowLoading = true;
  try {
    const response = await fetch(`/api/workflow-preferences?project_id=${projectId}`);
    const result = await response.json(); if(!response.ok)throw new Error(result.detail || 'Could not read workflow settings');
    if(projectId === activeProjectId){workflowData=result;workflowProject=projectId;renderSettingsView();if(desktopWorkspace==='export')renderExportWorkspace();}
  } catch(error){statusLine.textContent=error.message;}
  finally{workflowLoading=false;}
}
function workflowScopeValues(section) {
  return (workflowScope==='global' ? workflowData.global : workflowData.project)?.[section] || {};
}
function scopeToolbar() {
  return `<div class="workflow-scope"><label>Scope<select class="workflow-scope-select"><option value="global" ${workflowScope==='global'?'selected':''}>Global defaults</option><option value="project" ${workflowScope==='project'?'selected':''}>This project overrides</option></select></label><span class="panel-subtitle">Project overrides take precedence. Empty project fields inherit global defaults.</span></div>`;
}
const renderSettingsBeforeWorkflow = renderSettingsView;
renderSettingsView = function () {
  renderSettingsBeforeWorkflow();
  if(desktopWorkspace!=='settings')return;
  settingsView.querySelectorAll('.settings-section:not(.workflow-section)').forEach(section=>section.hidden=false);
  filterSettingsCategories();
  for(const id of ['saveGlobalSettings','revertGlobalSettings']){const button=document.getElementById(id);if(button && ['detector','exportprofiles'].includes(settingsCategory))button.hidden=true;}
  if(!['detector','exportprofiles'].includes(settingsCategory)){
    settingsView.querySelectorAll('.workflow-section').forEach(section=>section.hidden=true);return;
  }
  let section=document.getElementById('workflowPreferencesSection');
  if(!section){section=document.createElement('section');section.id='workflowPreferencesSection';section.className='settings-section workflow-section';settingsView.append(section);}
  section.hidden=false;
  section.classList.remove('category-hidden');
  if(workflowProject!==activeProjectId || !workflowData){rememberWorkflowDraft(section);section.innerHTML='<p>Loading workflow preferences…</p>';refreshWorkflowPreferences();return;}
  // Category changes rebuild these bounded forms; explicit Save persists them.
  if(section.dataset.category===settingsCategory && section.dataset.scope===workflowScope && section.dataset.draftKey===`${activeProjectId}:${settingsCategory}:${workflowScope}` && section.querySelector('#saveWorkflow'))return;
  rememberWorkflowDraft(section);
  section.dataset.draftKey=`${activeProjectId}:${settingsCategory}:${workflowScope}`;
  section.dataset.category=settingsCategory;section.dataset.scope=workflowScope;
  section.innerHTML=settingsCategory==='detector'?detectorForm():exportPreferencesForm();
  for(const draft of workflowDrafts.get(section.dataset.draftKey)||[]){const input=section.querySelector(draft.selector);if(input){input.value=draft.value;if(input.type==='checkbox')input.checked=draft.checked;}}
  section.querySelector('.workflow-scope-select').onchange=event=>{workflowScope=event.target.value;section.dataset.scope='';renderSettingsView();};
  section.querySelector('#saveWorkflow').onclick=()=>saveWorkflowSection(false);
  section.querySelector('#resetWorkflow').onclick=()=>saveWorkflowSection(true);
  if(settingsCategory==='detector'){
    section.querySelectorAll('[data-roi]').forEach(input=>input.oninput=()=>{if(workflowScope==='project')document.getElementById('inheritRoi').checked=false;updateRoiPreview();});
    section.querySelectorAll('[data-event-class]').forEach(input=>input.onchange=()=>{if(workflowScope==='project')document.getElementById('inheritEvents').checked=false;});
    for(const id of ['inheritRoi','inheritEvents'])section.querySelector('#'+id).parentElement.hidden=workflowScope==='global';
    section.querySelector('#inheritRoi').onchange=event=>{if(event.target.checked){section.querySelectorAll('[data-roi]').forEach(input=>input.value=workflowData.global_effective.roi[Number(input.dataset.roi)]);updateRoiPreview();}};
    section.querySelector('#inheritEvents').onchange=event=>{if(event.target.checked)section.querySelectorAll('[data-event-class]').forEach(input=>input.checked=workflowData.global_effective.enabled_events.includes(input.dataset.eventClass));};
    updateRoiPreview();
  } else {
    section.querySelector('#saveNamedPreset').onclick=saveNamedPreset;
    section.querySelectorAll('[data-delete-preset]').forEach(button=>button.onclick=async()=>{const response=await fetch(`/api/export-presets/${encodeURIComponent(button.dataset.deletePreset)}`,{method:'DELETE'});if(response.ok){section.dataset.category='';await refreshWorkflowPreferences();}});
  }
};
function detectorForm() {
  const own=workflowScopeValues('detector'),effective=workflowData.effective;
  const global=workflowData.global_effective;
  const inherited=workflowScope==='global'?global:effective;
  const value=key=>workflowScope==='project'?(own[key]??''):(own[key]??global[key]);
  return `<h3>BlockFront detector profile</h3>${scopeToolbar()}<p class="panel-subtitle">Saved settings apply to the next queued job. Existing events and edited clips stay unchanged. Queue uses one OCR worker; identical observations are deduplicated and Bot Kill/Assist remain excluded.</p><div class="workflow-fields">${workflowData.fields.map(field=>`<label>${escapeHtml(field.label)}<input type="number" step="any" min="${field.min}" max="${field.max}" data-detector="${field.key}" value="${value(field.key)}" placeholder="Inherited: ${global[field.key]}"></label>`).join('')}</div><h4>Enabled event classes</h4><label><input type="checkbox" id="inheritEvents" ${workflowScope==='project'&&!own.enabled_events?'checked':''}> Inherit event classes</label><div class="event-class-controls">${workflowData.event_types.map(kind=>`<label><input type="checkbox" data-event-class="${kind}" ${(own.enabled_events||inherited.enabled_events).includes(kind)?'checked':''}> ${escapeHtml(kind)}</label>`).join('')}</div><h4>Score HUD region (source frame proportions)</h4><label><input type="checkbox" id="inheritRoi" ${workflowScope==='project'&&!own.roi?'checked':''}> Inherit ROI</label><div class="roi-fields">${['X','Y','Width','Height'].map((label,index)=>`<label>${label}<input data-roi="${index}" type="number" step=".001" min="0" max="1" value="${(own.roi||inherited.roi)[index]}"></label>`).join('')}</div>${currentVideo()?`<figure class="roi-preview"><img src="/api/videos/${currentVideo().id}/thumbnail?time=${player.currentTime||0}" alt="Current source frame for ROI"><span id="scoreRoiBox"></span></figure>`:'<p class="panel-subtitle">Choose a source in Review to preview the score region.</p>'}<div class="workflow-actions"><button id="resetWorkflow">Reset this scope to inherited defaults</button><button class="primary" id="saveWorkflow">Save detector settings</button><span id="workflowStatus" role="status"></span></div>`;
}
function updateRoiPreview() {
  const box=document.getElementById('scoreRoiBox');if(!box)return;
  const values=[...document.querySelectorAll('[data-roi]')].map(input=>Number(input.value));
  Object.assign(box.style,{left:`${values[0]*100}%`,top:`${values[1]*100}%`,width:`${values[2]*100}%`,height:`${values[3]*100}%`});
}
function exportPreferencesForm() {
  const own=workflowScopeValues('export'),effective=workflowScope==='global'?workflowData.global_export:workflowData.effective_export;
  return `<h3>VEGAS profiles and export naming</h3>${scopeToolbar()}<div class="workflow-fields"><label>Project filename pattern<input id="workflowFilename" value="${escapeHtml(own.filename_pattern??(workflowScope==='project'?'':effective.filename_pattern))}" placeholder="Inherited: ${escapeHtml(effective.filename_pattern)}"></label><label>Preferred VEGAS executable<input id="workflowVegasExe" value="${escapeHtml(own.vegas_executable??(workflowScope==='project'?'':effective.vegas_executable))}" placeholder="Auto-discover installed VEGAS"></label></div><p class="panel-subtitle">Filename fields: {project}, {date}. A unique export number is always appended. Sources are referenced without dropping high-FPS frames. ${workflowData.integration.executable_found?'Installed/configured VEGAS found.':'VEGAS not found: configure its existing .exe path.'} Final render encoding, audio normalization, GPU scheduling and appending to an existing .veg are managed in VEGAS.</p><h4>Event marker labels</h4><div class="workflow-fields">${workflowData.event_types.map(kind=>`<label>${escapeHtml(kind)}<input data-marker-label="${kind}" maxlength="80" value="${escapeHtml(own.marker_labels?.[kind]||'')}" placeholder="${escapeHtml(effective.marker_labels?.[kind]||kind)}"></label>`).join('')}</div><div class="workflow-actions"><button id="resetWorkflow">Reset this scope to inherited defaults</button><button class="primary" id="saveWorkflow">Save export defaults</button><span id="workflowStatus" role="status"></span></div><h4>Named canvas / FPS presets</h4><div class="workflow-fields"><label>Name<input id="namedPresetName" maxlength="80" placeholder="Portrait 30 FPS"></label><label>Width<input id="namedPresetWidth" type="number" min="320" max="7680" value="${appSettings.vegas_width}"></label><label>Height<input id="namedPresetHeight" type="number" min="320" max="7680" value="${appSettings.vegas_height}"></label><label>FPS<input id="namedPresetFps" type="number" min="1" max="240" step="any" value="${appSettings.vegas_fps}"></label></div><button id="saveNamedPreset">Save named preset</button><div class="preset-list">${Object.entries(workflowData.presets).map(([name,settings])=>`<div><span>${escapeHtml(name)} · ${settings.vegas_width}×${settings.vegas_height} · ${settings.vegas_fps} FPS</span><button data-delete-preset="${escapeHtml(name)}">Remove preset</button></div>`).join('')||'<p>No custom presets yet.</p>'}</div>`;
}
async function saveWorkflowSection(reset) {
  const section=settingsCategory==='detector'?'detector':'export';const values={};
  if(section==='detector'){
    for(const input of document.querySelectorAll('[data-detector]'))if(input.value!=='')values[input.dataset.detector]=Number(input.value);
    if(workflowScope==='global'||!document.getElementById('inheritRoi').checked)values.roi=[...document.querySelectorAll('[data-roi]')].map(input=>Number(input.value));
    if(workflowScope==='global'||!document.getElementById('inheritEvents').checked)values.enabled_events=[...document.querySelectorAll('[data-event-class]:checked')].map(input=>input.dataset.eventClass);
  } else {
    const filename=document.getElementById('workflowFilename').value.trim(),executable=document.getElementById('workflowVegasExe').value.trim();
    if(filename)values.filename_pattern=filename;
    if(executable || workflowScope==='global')values.vegas_executable=executable;
    const labels=Object.fromEntries([...document.querySelectorAll('[data-marker-label]')].filter(input=>input.value.trim()).map(input=>[input.dataset.markerLabel,input.value.trim()]));
    if(Object.keys(labels).length)values.marker_labels=labels;
  }
  const status=document.getElementById('workflowStatus');
  try{
    const response=await fetch('/api/workflow-preferences',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({project_id:workflowScope==='global'?null:activeProjectId,section,values,reset})});
    const result=await response.json();if(!response.ok)throw new Error(result.detail||'Could not save preferences');
    const sectionElement=document.getElementById('workflowPreferencesSection');workflowDrafts.delete(sectionElement.dataset.draftKey);sectionElement.dataset.skipDraft='1';sectionElement.dataset.category='';await refreshWorkflowPreferences();document.getElementById('workflowStatus').textContent='Settings saved';
  }catch(error){status.textContent=error.message;}
}
async function saveNamedPreset(){
  const status=document.getElementById('workflowStatus');
  try{
    const response=await fetch('/api/export-presets',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:document.getElementById('namedPresetName').value,settings:{vegas_width:Number(document.getElementById('namedPresetWidth').value),vegas_height:Number(document.getElementById('namedPresetHeight').value),vegas_fps:Number(document.getElementById('namedPresetFps').value)}})});
    const result=await response.json();if(!response.ok)throw new Error(result.detail||'Could not save preset');document.getElementById('workflowPreferencesSection').dataset.category='';await refreshWorkflowPreferences();document.getElementById('workflowStatus').textContent='Preset saved';
  }catch(error){status.textContent=error.message;}
}
const exportWorkspaceBeforeWorkflow=renderExportWorkspace;
renderExportWorkspace=function(){
  exportWorkspaceBeforeWorkflow();
  if(!workflowData || workflowProject!==activeProjectId){refreshWorkflowPreferences();return;}
  let presets=document.getElementById('workspacePreset');
  if(!presets){const label=document.createElement('label');label.className='field';label.innerHTML='<span>Named export preset</span><select id="workspacePreset"></select>';document.getElementById('exportOptions').prepend(label);presets=label.querySelector('select');presets.onchange=()=>{const value=workflowData.presets[presets.value];if(value){for(const [id,key] of [['batchVegasWidth','vegas_width'],['batchVegasHeight','vegas_height'],['batchVegasFps','vegas_fps']])document.getElementById(id).value=value[key];renderExportWorkspace();}};}
  const previous=presets.value;presets.innerHTML='<option value="">Custom / inherited settings</option>'+Object.keys(workflowData.presets).map(name=>`<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`).join('');presets.value=previous;
};
const projectViewBeforePublishing=renderProjectView;
renderProjectView=function(){
  projectViewBeforePublishing();
  for(const button of document.querySelectorAll('[data-play-render]')){
    const render=finalRenders.find(render=>render.id===Number(button.dataset.playRender));if(render?.state!=='confirmed')continue;
    const prepare=document.createElement('button');prepare.textContent='Prepare publication';prepare.dataset.prepareRender=render.id;prepare.onclick=()=>openPublishingPreparation(render);button.parentElement.append(prepare);
  }
};
async function openPublishingPreparation(render){
  document.getElementById('publishingPreparation')?.remove();
  const dialog=document.createElement('dialog');dialog.id='publishingPreparation';dialog.className='publishing-dialog';
  dialog.innerHTML=`<h3>Publishing preparation · ${escapeHtml(fileName(render.path))}</h3><p class="panel-subtitle">Local draft for your confirmed final render. Save a caption/cover plan and download preparation metadata for your scheduler.</p><div id="publishingFields">Loading…</div><button id="closePublishing">Close</button>`;document.body.append(dialog);dialog.showModal();dialog.querySelector('#closePublishing').onclick=()=>dialog.close();dialog.onclose=()=>dialog.remove();
  try{
    const response=await fetch(`/api/final-renders/${render.id}/publishing`),draft=await response.json();if(!response.ok)throw new Error(draft.detail||'Could not read preparation');
    document.getElementById('publishingFields').innerHTML=`<div class="workflow-fields"><label>Title<input id="publishTitle" maxlength="150" value="${escapeHtml(draft.title)}"></label><label>Platform<select id="publishPlatform">${['both','instagram','youtube'].map(platform=>`<option ${draft.platform===platform?'selected':''}>${platform}</option>`).join('')}</select></label><label>Cover frame (seconds)<input id="publishCoverTime" type="number" min="0" max="${Math.max(0,render.duration-.001)}" step=".1" value="${draft.cover_seconds}"></label><label>Preparation state<select id="publishState"><option ${draft.state==='draft'?'selected':''}>draft</option><option ${draft.state==='ready'?'selected':''}>ready</option></select></label></div><label>Caption<textarea id="publishCaption" maxlength="5000">${escapeHtml(draft.caption)}</textarea></label><label>Hashtags<input id="publishHashtags" maxlength="1500" value="${escapeHtml(draft.hashtags)}"></label><label>Planned output variants<input id="publishVariants" maxlength="1000" value="${escapeHtml(draft.variants)}" placeholder="Reels 9:16, Shorts 9:16 — encoding in VEGAS"></label><img id="publishCover" class="publish-cover" src="/final-renders/${render.id}/thumbnail?time=${draft.cover_seconds}" alt="Chosen cover frame"><div class="workflow-actions"><button class="primary" id="savePublishDraft">Save preparation</button><button id="copyPublishCaption">Copy caption + hashtags</button><button id="downloadPublishDraft">Download preparation JSON</button><span id="publishingStatus" role="status"></span></div>`;
    document.getElementById('publishCoverTime').onchange=()=>document.getElementById('publishCover').src=`/final-renders/${render.id}/thumbnail?time=${Number(document.getElementById('publishCoverTime').value)}`;
    document.getElementById('savePublishDraft').onclick=()=>savePublishingDraft(render.id);
    document.getElementById('copyPublishCaption').onclick=async()=>{try{await navigator.clipboard.writeText([document.getElementById('publishCaption').value,document.getElementById('publishHashtags').value].filter(Boolean).join('\n\n'));document.getElementById('publishingStatus').textContent='Copied';}catch(_){document.getElementById('publishingStatus').textContent='Clipboard unavailable. Select and copy the caption manually.';}};
    document.getElementById('downloadPublishDraft').onclick=async()=>{if(!await savePublishingDraft(render.id))return;const response=await fetch(`/api/final-renders/${render.id}/publishing/download`);if(!response.ok){document.getElementById('publishingStatus').textContent='Could not download metadata';return;}const url=URL.createObjectURL(await response.blob());const link=document.createElement('a');link.href=url;link.download=`render-${render.id}-publishing.json`;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
    const coverDownload=document.createElement('button');coverDownload.textContent='Download cover image';coverDownload.id='downloadPublishCover';document.getElementById('downloadPublishDraft').after(coverDownload);
    coverDownload.onclick=async()=>{if(!await savePublishingDraft(render.id))return;try{const response=await fetch(`/final-renders/${render.id}/thumbnail?time=${Number(document.getElementById('publishCoverTime').value)}`);if(!response.ok)throw new Error('Could not prepare cover image');const url=URL.createObjectURL(await response.blob());const link=document.createElement('a');link.href=url;link.download=`render-${render.id}-cover.jpg`;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}catch(error){document.getElementById('publishingStatus').textContent=error.message;}};
  }catch(error){document.getElementById('publishingFields').textContent=error.message;}
}
async function savePublishingDraft(id){
  const status=document.getElementById('publishingStatus');
  try{const values={title:document.getElementById('publishTitle').value,caption:document.getElementById('publishCaption').value,hashtags:document.getElementById('publishHashtags').value,platform:document.getElementById('publishPlatform').value,cover_seconds:Number(document.getElementById('publishCoverTime').value),variants:document.getElementById('publishVariants').value,state:document.getElementById('publishState').value};const response=await fetch(`/api/final-renders/${id}/publishing`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(values)});const result=await response.json();if(!response.ok)throw new Error(result.detail||'Could not save preparation');status.textContent='Preparation saved';return true;}catch(error){status.textContent=error.message;return false;}
}
shortcutCommands.push(
  ['workflowSave','Workflow settings','Save current workflow preferences','',()=>document.getElementById('saveWorkflow')?.click(),'settings'],
  ['workflowReset','Workflow settings','Reset current workflow scope','',()=>document.getElementById('resetWorkflow')?.click(),'settings'],
  ['presetSave','Workflow settings','Save named export preset','',()=>document.getElementById('saveNamedPreset')?.click(),'settings'],
  ['settingsSearch','Workflow settings','Search settings categories','',()=>settingsSearch.focus(),'settings'],
  ['exportPreset','Workflow settings','Focus export preset selector','',()=>document.getElementById('workspacePreset')?.focus(),'export'],
  ['publishingSave','Publishing preparation','Save publication draft','',()=>document.getElementById('savePublishDraft')?.click(),'global'],
  ['publishingCopy','Publishing preparation','Copy publication caption','',()=>document.getElementById('copyPublishCaption')?.click(),'global'],
  ['publishingMetadata','Publishing preparation','Download publication metadata','',()=>document.getElementById('downloadPublishDraft')?.click(),'global'],
  ['publishingCover','Publishing preparation','Download cover image','',()=>document.getElementById('downloadPublishCover')?.click(),'global'],
  ['publishingClose','Publishing preparation','Close publication preparation','',()=>document.getElementById('closePublishing')?.click(),'global'],
);
