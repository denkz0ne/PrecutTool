/* Library detection selection and configurable commands. No detector data mutation. */
const detectionSelection = new Set();
let batchDetectionBusy = false;
function selectedDetectionVideos() {
  return projectVideos().filter(video => detectionSelection.has(video.id));
}
function renderDetectionCommand() {
  const button = document.getElementById('detectLibrary');
  if (!button) return;
  const selected = selectedDetectionVideos();
  button.textContent = selected.length ? `Detect selected (${selected.length})` : 'Detect all';
  button.disabled = batchDetectionBusy || !projectVideos().some(video => !video.missing);
  button.title = selected.length ? 'Detect events and propose clips for selected source videos' : 'Detect events and propose clips for all available videos in this project';
  document.getElementById('clearDetectionSelection').disabled = !selected.length;
}
async function detectLibraryVideos() {
  if (batchDetectionBusy) return;
  const selected = selectedDetectionVideos();
  const targets = (selected.length ? selected : projectVideos()).filter(video => !video.missing);
  batchDetectionBusy = true; renderDetectionCommand();
  let queued = 0, existing = 0, failed = 0;
  try {
    for (const video of targets) {
      try {
        const response = await fetch(`/api/videos/${video.id}/detect`, {method:'POST'});
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || 'Detection failed');
        result.already_queued ? existing++ : queued++;
      } catch (_) { failed++; }
      statusLine.textContent = `Detection: ${queued} queued · ${existing} already queued · ${failed} failed · ${targets.length} sources`;
    }
    await refreshDetectionState();
  } finally { batchDetectionBusy = false; renderDetectionCommand(); }
}
const detectBar = document.createElement('div');
detectBar.className = 'library-detection-bar';
detectBar.innerHTML = '<button id="detectLibrary">Detect all</button><button id="clearDetectionSelection" title="Clear detection selection">Clear</button>';
document.querySelector('.search-row').append(detectBar);
document.getElementById('detectLibrary').onclick = detectLibraryVideos;
document.getElementById('clearDetectionSelection').onclick = () => { detectionSelection.clear(); renderVideoList(); };
const renderLibraryBeforeTools = renderVideoList;
renderVideoList = function () {
  renderLibraryBeforeTools();
  detectBar.hidden = mediaMode === 'clips';
  if (mediaMode === 'clips') return;
  // Source detection selection stays independent from clip selection.
  for (const row of videoList.querySelectorAll('[data-virtual-index]')) {
    const item = virtualListItems.get(videoList)?.[Number(row.dataset.virtualIndex)];
    const video = item;
    if (!video) continue;
    const checkbox = document.createElement('input');
    checkbox.type = 'checkbox'; checkbox.className = 'detect-checkbox';
    checkbox.setAttribute('aria-label', 'Select source for detection');
    checkbox.checked = detectionSelection.has(video.id);
    checkbox.disabled = Boolean(video.missing);
    checkbox.onclick = event => event.stopPropagation();
    checkbox.onchange = () => {
      checkbox.checked ? detectionSelection.add(video.id) : detectionSelection.delete(video.id);
      renderVideoList();
    };
    row.prepend(checkbox);
  }
  renderDetectionCommand();
};

// Each command has its own persisted binding. Empty means disabled.
const shortcutCommands = [
  ['play','Playback','Play / pause (global outside text entry)','Space',()=>manualTogglePlay(),'global'],
  ['seekLeft','Playback','Seek / hold left','ArrowLeft',()=>startArrowHold('ArrowLeft')],
  ['seekRight','Playback','Seek / hold right','ArrowRight',()=>startArrowHold('ArrowRight')],
  ['secondLeft','Playback','Back one second','KeyA',()=>movePlayhead(-1)],
  ['secondRight','Playback','Forward one second','KeyS',()=>movePlayhead(1)],
  ['frameLeft','Playback','Previous frame','KeyQ',()=>movePlayhead(-frameStep())],
  ['frameRight','Playback','Next frame','KeyW',()=>movePlayhead(frameStep())],
  ['fullscreen','Playback','Fullscreen preview','',()=>document.getElementById('fullScreenPlayer').click()],
  ['mute','Playback','Mute / unmute preview','',()=>{player.muted=!player.muted;}],
  ['volumeUp','Playback','Increase preview volume','',()=>{player.volume=Math.min(1,player.volume+.05);document.getElementById('transportVolume').value=player.volume;}],
  ['volumeDown','Playback','Decrease preview volume','',()=>{player.volume=Math.max(0,player.volume-.05);document.getElementById('transportVolume').value=player.volume;}],
  ['clipStart','Editing','Set clip start','KeyX',()=>setClipBoundary('start')],
  ['clipEnd','Editing','Set clip end','KeyC',()=>setClipBoundary('end')],
  ['addClip','Editing','Add clip','KeyN',()=>addClipAtCursor()],
  ['selectClip','Editing','Mark selected and save','KeyP',()=>{if(activeItem()){statusField.value='selected';return save(true);}}],
  ['saveSelection','Editing','Save selection','Enter',()=>save(true)],
  ['saveClip','Editing','Save clip without changing state','',()=>save(false)],
  ['deleteClip','Editing','Delete current clip','Delete',()=>deleteCurrent()],
  ['candidate','Editing','Mark candidate','',()=>{if(activeItem()){statusField.value='candidate';return save(false);}}],
  ['draft','Editing','Mark draft','',()=>{if(activeItem()){statusField.value='draft';return save(false);}}],
  ['playClip','Editing','Play current clip','',()=>{if(activeItem())playClip(activeId);}],
  ['exportClip','Editing','Export current clip','',()=>{if(activeItem())return exportSelectedClip(activeId,document.getElementById('detectLibrary'));}],
  ['addTag','Editing','Focus tag entry','',()=>tagInput.focus()],
  ['changeMatch','Editing','Change match association','',()=>document.getElementById('changeVideoMatch')?.click()],
  ['nextClip','Navigation','Next clip','',()=>navigateReviewClip(1)],
  ['previousClip','Navigation','Previous clip','',()=>navigateReviewClip(-1)],
  ['nextVideo','Navigation','Next video','',()=>navigateReviewVideo(1)],
  ['previousVideo','Navigation','Previous video','',()=>navigateReviewVideo(-1)],
  ['projects','Navigation','Projects','',()=>setWorkspace('projects'),'global'],
  ['review','Navigation','Review','',()=>setWorkspace('review'),'global'],
  ['export','Navigation','Export','',()=>setWorkspace('export'),'global'],
  ['settings','Navigation','Settings','',()=>setWorkspace('settings'),'global'],
  ['library','Navigation','Toggle source panel','',()=>toggleCompactDrawer('media')],
  ['inspector','Navigation','Toggle inspector','',()=>toggleCompactDrawer('inspector')],
  ['search','Navigation','Focus library search','',()=>videoSearch.focus()],
  ['done','Detection & project','Mark done / undo done','',()=>toggleVideoDone()],
  ['detectCurrent','Detection & project','Detect current video','',()=>detectCurrentVideo()],
  ['detectBatch','Detection & project','Detect all / selected','',()=>detectLibraryVideos()],
  ['cancelDetection','Detection & project','Cancel current detection','',()=>{if(currentVideo())return cancelDetection(currentVideo().id);}],
  ['acceptProposal','Detection & project','Create proposed draft clips','',()=>document.getElementById('applyProposal')?.click()],
  ['clearDetection','Detection & project','Clear detection selection','',()=>document.getElementById('clearDetectionSelection').click()],
  ['deleteVideo','Detection & project','Delete current video entry','',()=>deleteCurrentVideo()],
  ['pauseQueue','Detection & project','Pause / resume detection','',()=>toggleDetectionQueue(),'global'],
  ['scan','Detection & project','Scan project folders','',()=>scanProjectFolders(),'global'],
  ['renders','Detection & project','Refresh final renders','',()=>refreshFinalRenderList(),'global'],
  ['matches','Detection & project','Sync BlockFront matches','',()=>syncMatchesFromSettings(),'settings'],
  ['saveProject','Detection & project','Save project settings','',()=>saveProjectSettings(),'projects'],
  ['createProject','Detection & project','Create project','',()=>createProject(),'projects'],
  ['archiveProject','Detection & project','Archive project','',()=>archiveProject(),'projects'],
  ['deleteProject','Detection & project','Delete project','',()=>deleteProject(),'projects'],
  ['exportSelected','Export & maintenance','Export selected clips','',()=>exportMarkedClips(),'export'],
  ['selectFiltered','Export & maintenance','Select filtered clips','',()=>document.getElementById('selectFilteredExport').click(),'export'],
  ['clearExport','Export & maintenance','Clear export selection','',()=>document.getElementById('clearWorkspaceExport').click(),'export'],
  ['exportHistory','Export & maintenance','Refresh export history','',()=>loadVegasExportHistory(),'export'],
  ['saveSettings','Export & maintenance','Save general settings','',()=>saveGlobalSettings(),'settings'],
  ['backup','Export & maintenance','Download database backup','',()=>downloadDatabaseBackup(),'settings'],
  ['diagnostics','Export & maintenance','Download diagnostics','',()=>downloadDiagnosticsBundle(),'settings'],
  ['restoreBackup','Export & maintenance','Restore database backup','',()=>restoreDatabaseFromSettings(),'settings'],
  ['clearCache','Export & maintenance','Clear temporary cache','',()=>clearTemporaryCacheFromSettings(),'settings'],
  ['notices','Export & maintenance','Download third-party notices','',()=>downloadThirdPartyNotices(),'settings'],
  ['scaleUp','Appearance','Increase interface size','Ctrl+Equal',()=>adjustInterfaceScale(0.05),'global'],
  ['scaleDown','Appearance','Decrease interface size','Ctrl+Minus',()=>adjustInterfaceScale(-0.05),'global'],
  ['scaleReset','Appearance','Reset interface size','Ctrl+Digit0',()=>adjustInterfaceScale(0),'global'],
];
function navigateReviewClip(direction) {
  const clips = sourceItems(); if (!clips.length) return;
  const index = clips.findIndex(clip => clip.id === activeId);
  selectClip(clips[Math.max(0,Math.min(clips.length-1,index+direction))].id,true);
}
function navigateReviewVideo(direction) {
  const sources = projectVideos(); if (!sources.length) return;
  const index = sources.findIndex(video => video.source === currentSource);
  selectVideo(sources[Math.max(0,Math.min(sources.length-1,index+direction))].source);
}
function shortcutChord(event) {
  if (['ControlLeft','ControlRight','ShiftLeft','ShiftRight','AltLeft','AltRight','MetaLeft','MetaRight'].includes(event.code)) return null;
  return [event.ctrlKey || event.metaKey ? 'Ctrl' : '',event.altKey?'Alt':'',event.shiftKey?'Shift':'',event.code].filter(Boolean).join('+');
}
function shortcutLabel(chord) {
  return chord ? chord.replace(/Key|Digit/g,'').replace('Equal','=').replace('Minus','−') : 'Disabled';
}
function shortcutValues() {
  return Object.fromEntries(shortcutCommands.map(([id,,,binding])=>[id,appSettings.keyboard_shortcuts?.[id] ?? binding]));
}
let shortcutDraft = null;
const renderSettingsBeforeTools = renderSettingsView;
renderSettingsView = function () {
  renderSettingsBeforeTools();
  const section = settingsView.querySelector('[data-category="shortcuts"]');
  for (const id of ['saveGlobalSettings','revertGlobalSettings']) {
    const button = document.getElementById(id); if(button) button.hidden = settingsCategory === 'shortcuts';
  }
  const matchShortcut = section?.querySelector('[data-shortcut="changeMatch"]')?.closest('.shortcut-row');
  if (matchShortcut) matchShortcut.hidden = !matchAnalysisEnabled();
  if (!section || section.dataset.commandsBuilt) return;
  section.dataset.commandsBuilt = '1'; shortcutDraft = shortcutValues();
  section.innerHTML = '<h3>Keyboard shortcuts</h3><p class="panel-subtitle">Click a binding and press the desired keys. Clear disables it. Shortcuts do not fire while editing text or using a focused control. Navigation in lists: Up / Down. Space plays/pauses globally outside text entry and never selects rows. Ctrl+Space or Shift+Space toggles the focused list selection. P picks, Shift+X rejects, U clears and M marks Maybe. Escape closes menus and panels. Windows editing and window shortcuts remain managed by Windows.</p><div id="shortcutRows"></div><div class="shortcut-actions"><button id="resetShortcuts">Restore defaults</button><button id="saveShortcuts" class="primary">Save shortcuts</button><span id="shortcutStatus" role="status"></span></div>';
  renderShortcutRows();
  section.querySelector('#resetShortcuts').onclick = () => {shortcutDraft=Object.fromEntries(shortcutCommands.map(([id,,,binding])=>[id,binding]));renderShortcutRows();};
  section.querySelector('#saveShortcuts').onclick = saveShortcutSettings;
};
function renderShortcutRows() {
  const rows = document.getElementById('shortcutRows'); rows.replaceChildren();
  let previousGroup = '';
  for (const [id,group,label] of shortcutCommands) {
    if (group !== previousGroup) {const heading=document.createElement('h4');heading.textContent=group;rows.append(heading);previousGroup=group;}
    const row = document.createElement('div');row.className='shortcut-row';
    row.hidden = id === 'changeMatch' && !matchAnalysisEnabled();
    row.innerHTML=`<span>${escapeHtml(label)}</span><button data-shortcut="${id}">${escapeHtml(shortcutLabel(shortcutDraft[id]))}</button><button class="clear-shortcut" title="Disable ${escapeHtml(label)}">Clear</button>`;
    const capture = row.querySelector('[data-shortcut]');
    capture.onclick=()=>{capture.textContent='Press keys…';capture.dataset.capturing='1';capture.focus();};
    capture.onkeydown=event=>{
      if (!capture.dataset.capturing) return;
      event.preventDefault();event.stopPropagation();
      if(event.code==='Escape'){delete capture.dataset.capturing;capture.textContent=shortcutLabel(shortcutDraft[id]);return;}
      const chord=shortcutChord(event);if(!chord)return;
      if(['Ctrl+KeyW','Ctrl+KeyQ','Ctrl+KeyC','Ctrl+KeyV','Ctrl+KeyX','Ctrl+KeyA','Ctrl+KeyZ','Ctrl+KeyY','Alt+F4','F11','F12','Ctrl+Shift+KeyI'].includes(chord)){document.getElementById('shortcutStatus').textContent='Reserved for Windows or native editing';return;}
      const conflict=shortcutCommands.find(([other])=>other!==id&&shortcutDraft[other]===chord);
      if(conflict){document.getElementById('shortcutStatus').textContent=`Already assigned: ${conflict[2]}. Clear it first.`;return;}
      shortcutDraft[id]=chord;delete capture.dataset.capturing;capture.textContent=shortcutLabel(chord);document.getElementById('shortcutStatus').textContent='Unsaved changes';
    };
    row.querySelector('.clear-shortcut').onclick=()=>{shortcutDraft[id]='';delete capture.dataset.capturing;capture.textContent='Disabled';document.getElementById('shortcutStatus').textContent='Unsaved changes';};
    rows.append(row);
  }
}
async function saveShortcutSettings() {
  const status=document.getElementById('shortcutStatus');
  try {
    const response=await fetch('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({settings:{keyboard_shortcuts:shortcutDraft}})});
    const result=await response.json();if(!response.ok)throw new Error(result.detail || 'Could not save shortcuts');
    appSettings=result;status.textContent='Shortcuts saved';
  } catch(error){status.textContent=error.message;}
}
window.precutShortcutsReady = true;
function isTextEntry(target) {
  if(target.isContentEditable || target.closest('textarea,[contenteditable="true"],[role="textbox"]'))return true;
  const input=target.closest('input');
  return Boolean(input && !['checkbox','radio','range','button','submit','reset','file','color'].includes(input.type));
}
function focusedListRecord(target) {
  const row=target.closest('[data-virtual-index]');if(!row)return null;
  let container=row.parentElement;
  while(container && !virtualListItems.has(container))container=container.parentElement;
  const item=container && virtualListItems.get(container)?.[Number(row.dataset.virtualIndex)];
  return item ? {item,container,index:row.dataset.virtualIndex}:null;
}
function toggleFocusedListSelection(target) {
  const record=focusedListRecord(target);if(!record)return false;
  const {item,container,index}=record;
  if(target.matches('input[type="checkbox"]')){
    if(target.disabled)return true;
    target.checked=!target.checked;target.dispatchEvent(new Event('change',{bubbles:true}));
  }else if('start' in item){
    exportSelection.has(item.id)?exportSelection.delete(item.id):exportSelection.add(item.id);
    if(container===videoList)renderVideoList();else if(container===clipList)renderClipList();else renderExportWorkspace();
    rememberReview();
  }else{
    if(item.missing)return true;
    detectionSelection.has(item.id)?detectionSelection.delete(item.id):detectionSelection.add(item.id);
    renderVideoList();
  }
  const row=container.querySelector(`[data-virtual-index="${index}"]`);
  (row?.matches('button')?row:row?.querySelector('button,input'))?.focus({preventScroll:true});
  return true;
}
let consumedSpace=false;
document.addEventListener('keydown',event=>{
  const target=event.target;
  const chord=shortcutChord(event); if(!chord)return;
  if(event.code==='Space' && !isTextEntry(target) && !target.closest('[data-capturing]')){
    if(!event.altKey && (event.ctrlKey || event.metaKey || event.shiftKey)){
      if(focusedListRecord(target)){event.preventDefault();consumedSpace=true;if(!event.repeat)toggleFocusedListSelection(target);return;}
    }else if(chord==='Space'){
      event.preventDefault();consumedSpace=true;if(shortcutValues().play==='Space' && !event.repeat && currentVideo())manualTogglePlay();return;
    }
  }
  // Browser zoom must never substitute for element/text scaling, even if disabled.
  if(['Ctrl+Equal','Ctrl+Shift+Equal','Ctrl+Minus','Ctrl+Digit0'].includes(chord))event.preventDefault();
  const values=shortcutValues();
  const command=shortcutCommands.find(([id])=>values[id]===chord);
  if(!command)return;
  const flagCommand=['selectClip','rejectClip','draft','candidate','play'].includes(command[0]) && !isTextEntry(target) && !target.closest('dialog,[role="dialog"]');
  if(target.closest('input,select,textarea,button,a,summary,[contenteditable="true"],[role="button"],[role="separator"]') && !flagCommand && !(command[1]==='Appearance' && chord.startsWith('Ctrl+')))return;
  const scope=command[5] || 'review';if(scope!=='global'&&desktopWorkspace!==scope)return;
  event.preventDefault();
  if(event.repeat)return;
  Promise.resolve(command[4]()).catch(error=>{statusLine.textContent=error.message;});
});
document.addEventListener('keyup',event=>{if(event.code==='Space'&&consumedSpace){event.preventDefault();consumedSpace=false;}if(arrowHold)finishArrowHold(arrowHold.key);});
