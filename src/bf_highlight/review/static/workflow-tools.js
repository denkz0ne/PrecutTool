/* Settings inheritance and export presets. */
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
shortcutCommands.push(
  ['workflowSave','Workflow settings','Save current workflow preferences','',()=>document.getElementById('saveWorkflow')?.click(),'settings'],
  ['workflowReset','Workflow settings','Reset current workflow scope','',()=>document.getElementById('resetWorkflow')?.click(),'settings'],
  ['presetSave','Workflow settings','Save named export preset','',()=>document.getElementById('saveNamedPreset')?.click(),'settings'],
  ['settingsSearch','Workflow settings','Search settings categories','',()=>settingsSearch.focus(),'settings'],
  ['exportPreset','Workflow settings','Focus export preset selector','',()=>document.getElementById('workspacePreset')?.focus(),'export'],
);
