/* Shared record context menus. Opening a menu never changes the playback or selection. */
let contextMenuState = null;
let contextWritePending = false;
function contextEditable(target) {
  return Boolean(target.isContentEditable || target.closest('input,textarea,select,[contenteditable]:not([contenteditable="false"]),[role="textbox"]'));
}
function contextRecord(target, point) {
  if(target.closest('[data-context-preview]'))return {kind:'preview',video:currentVideo(),element:player};
  const event = target.closest('[data-event-time]');
  if (event) return {kind:'event', time:Number(event.dataset.eventTime), eventType:event.dataset.eventType || '', video:currentVideo(), element:event};
  const clipElement = target.closest('[data-clip-id]');
  if (clipElement) { const clip=items.find(item=>item.id===Number(clipElement.dataset.clipId)); if(clip)return {kind:'clip',item:clip,element:clipElement}; }
  const finalElement=target.closest('[data-final-render-id]');
  if(finalElement){const render=finalRenders.find(item=>item.id===Number(finalElement.dataset.finalRenderId));if(render)return {kind:'render',item:render,element:finalElement};}
  const projectElement=target.closest('[data-project-id]');
  if(projectElement){const project=projects.find(item=>item.id===Number(projectElement.dataset.projectId));if(project)return {kind:'project',item:project,element:projectElement};}
  const record=focusedListRecord(target);
  if(record)return {kind:'start' in record.item?'clip':'video',item:record.item,element:target.closest('[data-virtual-index]'),container:record.container};
  if(target.closest('#trim'))return {kind:'timeline',video:currentVideo(),time:point ? rangeTime(point) : Number(player.currentTime || 0),element:trim};
  if(target===player || target.closest('.viewer'))return {kind:'preview',video:currentVideo(),element:player};
  return null;
}
function contextAction(label, run, reason='') { return {label,run,reason}; }
async function contextRequest(url, method='GET', body) {
  const response=await fetch(url,{method,...(body===undefined?{}:{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})});
  let result;try{result=await response.json();}catch(_){result={};}
  if(!response.ok)throw new Error(result.detail || `Command failed (${response.status})`);
  return result;
}
function refreshContextLists() {
  renderVideoList();renderClipList();renderTimeline();renderClipExportActions();
  if(desktopWorkspace==='export')renderExportWorkspace();
  if(typeof renderReviewStrip==='function')renderReviewStrip();
  rememberReview();
}
async function contextFlag(clips, status) {
  if(contextWritePending || flagWritePending)return;
  contextWritePending=true;flagWritePending=true;renderReviewStrip();
  try {
    for(const clip of clips){
      await contextRequest(`/api/highlights/${clip.id}/flag`,'POST',{status});
      recordReviewDecision(clip.id,clip.source,status);
      clip.status=status;clip.approved=status==='selected';
      const currentRecord=items.find(item=>item.id===clip.id);
      if(currentRecord){currentRecord.status=status;currentRecord.approved=status==='selected';}
      if(status==='rejected')exportSelection.delete(clip.id);
      if(activeId===clip.id){statusField.value=status;renderStatusButtons();}
    }
    statusLine.textContent=`${flagNames[status]} · ${clips.length} clip(s)`;
  } finally {contextWritePending=false;flagWritePending=false;refreshContextLists();}
}
async function contextReview(videosToReview, status) {
  for(const video of videosToReview){await contextRequest(`/api/videos/${video.id}/review`,'POST',{review_status:status});video.review_status=status;const currentRecord=videos.find(item=>item.id===video.id);if(currentRecord)currentRecord.review_status=status;}
  statusLine.textContent=`${videosToReview.length} video(s) ${status==='done'?'reviewed':'reopened as draft'}`;
  refreshContextLists();
}
async function contextAddRecord(url, body) {
  await contextRequest(url,'POST',body);
  const refreshed=await contextRequest('/api/highlights');
  const existing=new Set(items.map(item=>item.id));
  items.push(...refreshed.filter(item=>!existing.has(item.id)));
  refreshContextLists();statusLine.textContent='New clip created; existing edits preserved';
}
async function contextCopyPath(kind,id){const result=await contextRequest(`/api/desktop/items/${kind}/${id}/path`);await navigator.clipboard.writeText(result.path);statusLine.textContent='File path copied';}
function contextFileActions(kind,item,missing) {
  return [contextAction('Reveal in Explorer',async()=>{
    const result=await window.precutToolDesktop.revealLibraryItem(kind,item.id);
    if(result?.ok===false)throw new Error(result.error || 'Could not reveal file');
  },missing || (!window.precutToolDesktop?.revealLibraryItem?'Desktop file reveal unavailable':'')),contextAction('Copy file path',()=>contextCopyPath(kind,item.id),missing || (!navigator.clipboard?'Clipboard unavailable':''))];
}
function contextSource(clip){return videos.find(video=>video.source===clip.source);}
function contextBusy(video){return ['queued','detecting'].includes(detectionStates[video?.id]?.state);}
function contextBatchClips(){return projectItems().filter(clip=>exportSelection.has(clip.id));}
async function contextDetect(videosToDetect){
  if(batchDetectionBusy)return;
  batchDetectionBusy=true;renderDetectionCommand();
  let queued=0,failed=0;
  try{for(const video of videosToDetect){try{await contextRequest(`/api/videos/${video.id}/detect`,'POST');queued++;}catch(_){failed++;}}await refreshDetectionState();statusLine.textContent=`Detection: ${queued} queued · ${failed} failed · ${videosToDetect.length} sources`;}finally{batchDetectionBusy=false;renderDetectionCommand();}
}
async function contextOpenProject(project){
  projectSelector.value=String(project.id);
  await projectSelector.onchange();
  setWorkspace('projects');
}
function contextCommands(record) {
  const actions=[], busy=contextWritePending || flagWritePending?'A review change is being saved':'';
  if(record.kind==='clip'){
    const clip=record.item, source=contextSource(clip), missing=!source || source.missing?'Source media missing':'';
    actions.push(contextAction('Play clip',()=>playClip(clip.id),missing),contextAction('Edit boundaries / metadata',()=>{selectClip(clip.id);setWorkspace('review');category.focus();}));
    actions.push(contextAction(exportSelection.has(clip.id)?'Remove from export selection':'Select for export',()=>{exportSelection.has(clip.id)?exportSelection.delete(clip.id):exportSelection.add(clip.id);refreshContextLists();}));
    for(const [state,label] of [['selected','Pick'],['rejected','Reject'],['draft','Clear flag'],['candidate','Maybe']])actions.push(contextAction(label,()=>contextFlag([clip],state),busy));
    actions.push(contextAction('Edit tags',()=>{selectClip(clip.id);setWorkspace('review');tagInput.focus();}));
    actions.push(contextAction('Duplicate clip',()=>contextAddRecord(`/api/highlights/${clip.id}/duplicate`),busy || (contextBusy(source)?'Wait for detection to finish':'')));
    actions.push(contextAction('Export this clip to VEGAS',()=>exportClipsToVegas([clip.id],record.element),missing || (contextBusy(source)?'Detection is running for this source':'')));
    actions.push(contextAction('View export history',()=>{setWorkspace('export');document.getElementById('vegasExportHistory')?.scrollIntoView({block:'nearest'});}));
    actions.push(...contextFileActions('clip',clip,missing));
    actions.push(contextAction('Delete clip record',async()=>{
      if(!confirm(`Delete clip "${clip.category}" from PrecutTool? Original media remains available.`))return;
      await contextRequest(`/api/highlights/${clip.id}`,'DELETE');items=items.filter(item=>item.id!==clip.id);exportSelection.delete(clip.id);
      if(activeId===clip.id){activeId=null;renderEditor();}
      refreshContextLists();statusLine.textContent='Clip record deleted';
    },busy));
    const batch=contextBatchClips();
    if(batch.length>1){actions.push(null);for(const [state,label] of [['selected','Pick'],['rejected','Reject'],['draft','Clear flags'],['candidate','Maybe']])actions.push(contextAction(`${label} export selection (${batch.length} clips)`,()=>contextFlag(batch,state),busy));actions.push(contextAction(`Export selected (${batch.length} clips)`,()=>exportMarkedClipsButton.click(),batch.some(item=>!contextSource(item) || contextSource(item).missing)?'Selection contains missing source media':exportMarkedClipsButton.disabled?'No exportable selected clips':''));}
  }else if(record.kind==='video'){
    const video=record.item,missing=video.missing?'Source media missing':'', detectionBusy=contextBusy(video);
    actions.push(contextAction('Open / review source',()=>{selectVideo(video.source);setWorkspace('review');},missing));
    actions.push(contextAction(detectionStates[video.id]?'Redetect source':'Detect source',()=>contextDetect([video]),missing || (detectionBusy?'Detection already queued or running':batchDetectionBusy?'Detection queue command in progress':'')));
    if(detectionBusy)actions.push(contextAction('Cancel detection',()=>cancelDetection(video.id)));
    actions.push(contextAction(video.review_status==='done'?'Undo reviewed → draft':'Mark reviewed',()=>contextReview([video],video.review_status==='done'?'in_progress':'done')));
    actions.push(contextAction(detectionSelection.has(video.id)?'Remove from detection selection':'Select for batch detection',()=>{detectionSelection.has(video.id)?detectionSelection.delete(video.id):detectionSelection.add(video.id);renderVideoList();},missing));
    actions.push(contextAction('Relink missing source',()=>relinkVideo(video.id),video.missing?'':'Source is available; relink is for missing media'));
    actions.push(contextAction('Match association',()=>{selectVideo(video.source);setWorkspace('review');document.getElementById('changeVideoMatch')?.click();document.getElementById('videoMatchPanel')?.scrollIntoView({block:'nearest'});},missing));
    actions.push(contextAction('Source information',()=>{statusLine.textContent=`${fileName(video.source)} · ${formatClipTime(video.duration)} · ${video.fps || '?'} FPS · ${video.clip_count || 0} clips`;}));
    actions.push(...contextFileActions('video',video,missing));
    actions.push(contextAction('Move source to Recycle Bin',()=>{selectVideo(video.source);return deleteCurrentVideo();},missing || (detectionBusy?'Wait for detection to finish':'')));
    const batch=selectedDetectionVideos();if(batch.length){actions.push(null);actions.push(contextAction(`Detect selection (${batch.length} sources)`,()=>contextDetect(batch),batchDetectionBusy?'Detection queue command in progress':batch.some(video=>video.missing)?'Selection contains missing source media':batch.some(contextBusy)?'Selection contains queued or running sources':''));actions.push(contextAction(`Mark selection reviewed (${batch.length} sources)`,()=>contextReview(batch,'done')),contextAction(`Undo reviewed selection → draft (${batch.length} sources)`,()=>contextReview(batch,'in_progress')));}
  }else if(record.kind==='event'){
    const missing=!record.video || record.video.missing?'Source media missing':'';
    actions.push(contextAction(`Seek ${formatClipTime(record.time)} ${record.eventType}`,()=>{player.currentTime=record.time;renderTimeline();},missing),contextAction('Inspect event',()=>{statusLine.textContent=`Event ${record.eventType || 'unknown'} at ${formatClipTime(record.time)}; source event retained`;}));
    actions.push(contextAction('Create padded clip from event',()=>contextAddRecord(`/api/videos/${record.video.id}/event-clip`,{time:record.time,event_type:record.eventType}),missing || (contextBusy(record.video)?'Wait for detection to finish':'') || (!record.eventType?'Event type unavailable':'')));
  }else if(record.kind==='timeline'){
    const missing=!record.video || record.video.missing?'Source media missing':'';
    actions.push(contextAction(`Seek here · ${formatClipTime(record.time)}`,()=>{player.currentTime=record.time;renderTimeline();},missing),contextAction('Start new range here',()=>{player.currentTime=record.time;beginNewRange();},missing));
    actions.push(contextAction('Set range start here',()=>{player.currentTime=record.time;workStart=clampTime(record.time);setClipBoundary('start');},missing || (!activeItem()&&!window.precutDraftRangeActive?'Select a clip or start a new range':'')),contextAction('Set range end here',()=>{player.currentTime=record.time;workEnd=clampTime(record.time);setClipBoundary('end');},missing || (!activeItem()&&!window.precutDraftRangeActive?'Select a clip or start a new range':'')));
    actions.push(contextAction('Create clip from range',()=>document.getElementById('createRangeClip').click(),missing || (!window.precutDraftRangeActive?'Start a new range first':'')));
  }else if(record.kind==='preview'){
    const missing=!record.video || record.video.missing?'Source media missing':'';
    actions.push(contextAction(player.paused?'Play':'Pause',manualTogglePlay,missing),contextAction('Previous source frame',()=>movePlayhead(-frameStep()),missing),contextAction('Next source frame',()=>movePlayhead(frameStep()),missing),contextAction('Fullscreen',()=>document.getElementById('fullScreenPlayer').click(),missing),contextAction(player.muted?'Unmute':'Mute',()=>{player.muted=!player.muted;},missing),contextAction('Start new range at cursor',beginNewRange,missing));
  }else if(record.kind==='project'){
    const project=record.item;
    actions.push(contextAction('Open project',()=>contextOpenProject(project)),contextAction('Scan folders',async()=>{await contextOpenProject(project);await scanProjectFolders();}),contextAction('Project settings',async()=>{await contextOpenProject(project);app.classList.add('project-details-open');document.getElementById('projectName')?.focus();}));
    actions.push(contextAction(detectionQueue.paused?'Resume detection queue':'Pause detection queue',toggleDetectionQueue,!detectionQueue.paused && !detectionQueue.queued && !detectionQueue.active?'Detection queue is idle':''));
    actions.push(contextAction('Download database backup',downloadDatabaseBackup));
    actions.push(contextAction('Archive project',async()=>{
      if(!confirm(`Archive project "${project.name}"?`))return;
      await contextRequest(`/api/projects/${project.id}/archive`,'POST');await loadData();
    },project.id===1?'Default project cannot be archived':''));
    actions.push(contextAction('Delete empty project',async()=>{if(!confirm(`Delete empty project "${project.name}"?`))return;await contextRequest(`/api/projects/${project.id}`,'DELETE');await loadData();},project.id===1?'Default project cannot be deleted':Number(project.video_count || 0)||Number(project.clip_count || 0)?'Only an empty project can be deleted':''));
  }else if(record.kind==='render'){
    const render=record.item, missing=['missing','invalid','stabilizing'].includes(render.state)?`Render ${render.state}`:'';
    actions.push(contextAction('Preview final render',()=>document.querySelector(`[data-play-render="${render.id}"]`)?.click(),missing || (!['candidate','confirmed'].includes(render.state)?'Confirm this candidate before playback':'')));
    actions.push(contextAction('Confirm final render',()=>changeFinalRenderState(render.id,'confirmed'),!['candidate','rejected'].includes(render.state)?'Already confirmed or unavailable':''),contextAction(render.state==='confirmed'?'Unmark final render':'Reject candidate',()=>changeFinalRenderState(render.id,'rejected'),!['candidate','confirmed'].includes(render.state)?'Candidate unavailable':''));
    actions.push(...contextFileActions('render',render,missing));
  }
  return actions;
}
function closeContextMenu(restore=true){
  if(!contextMenuState)return;
  const {menu,trigger,expandedTrigger,record}=contextMenuState;contextMenuState=null;menu.remove();expandedTrigger?.setAttribute('aria-expanded','false');
  if(restore){
    let target=trigger?.isConnected?trigger:null;
    if(!target && record?.kind==='video' && record.item?.id)target=videoList.querySelector(`.video-row[data-video-id="${record.item.id}"]`);
    target?.focus({preventScroll:true});
  }
}
function positionContextMenu(){
  if(!contextMenuState)return;
  const {menu,x,y}=contextMenuState, margin=8;
  const width=document.documentElement.clientWidth,height=document.documentElement.clientHeight;
  menu.style.maxWidth=`${Math.max(0,width-margin*2)}px`;menu.style.maxHeight=`${Math.max(0,height-margin*2)}px`;
  menu.style.left=`${Math.max(margin,Math.min(x,width-menu.getBoundingClientRect().width-margin))}px`;
  menu.style.top=`${Math.max(margin,Math.min(y,height-menu.getBoundingClientRect().height-margin))}px`;
}
function showContextMenu(record,trigger,point){
  closeContextMenu(false);document.getElementById('clipActionMenu')?.remove();
  const menu=document.createElement('div');menu.id='recordContextMenu';menu.className='record-context-menu';menu.setAttribute('role','menu');menu.setAttribute('aria-label',`${record.kind} actions`);
  menu.style.fontSize=`${14 * desktopScale()}px`;
  for(const action of contextCommands(record)){
    if(!action){const divider=document.createElement('hr');divider.setAttribute('role','separator');menu.append(divider);continue;}
    const button=document.createElement('button');button.type='button';button.setAttribute('role','menuitem');button.tabIndex=-1;
    const label=document.createElement('span');label.textContent=action.label;button.append(label);
    if(action.reason){button.setAttribute('aria-disabled','true');button.title=action.reason;const reason=document.createElement('small');reason.textContent=action.reason;button.append(reason);}
    button.onclick=event=>{event.stopPropagation();if(action.reason)return;closeContextMenu();Promise.resolve().then(action.run).catch(error=>{statusLine.textContent=error.message;});};
    menu.append(button);
  }
  if(!menu.children.length)return;
  const rect=trigger.getBoundingClientRect();
  contextMenuState={menu,trigger,record,expandedTrigger:trigger.closest('[data-context-trigger]'),x:point?.clientX??rect.left,y:point?.clientY??rect.bottom};
  contextMenuState.expandedTrigger?.setAttribute('aria-expanded','true');document.body.append(menu);positionContextMenu();menu.querySelector('[role="menuitem"]')?.focus({preventScroll:true});
}
showClipActions=function(clip,trigger){showContextMenu({kind:'clip',item:clip,element:trigger.closest('[data-virtual-index]') || trigger},trigger);};
document.addEventListener('contextmenu',event=>{
  if(event.target===player && (typeof navigationValues!=='function' || navigationValues().preview_right_click_action==='frame_back')){event.preventDefault();event.stopImmediatePropagation();return;}
  if(contextEditable(event.target))return;
  const record=contextRecord(event.target,event);if(!record)return;
  event.preventDefault();event.stopImmediatePropagation();showContextMenu(record,event.target.closest('button,[tabindex]') || record.element,event);
},true);
document.addEventListener('pointerdown',event=>{
  if(contextMenuState && !contextMenuState.menu.contains(event.target))closeContextMenu(false);
  if(event.button===0 && event.target.closest('[data-context-trigger]')){event.preventDefault();event.stopImmediatePropagation();return;}
  if(event.button===2 && event.target!==player && !contextEditable(event.target) && contextRecord(event.target,event)){event.stopImmediatePropagation();}
},true);
document.addEventListener('keydown',event=>{
  if(contextMenuState){
    if(event.code==='Space'){event.preventDefault();event.stopImmediatePropagation();if(!event.repeat && !event.ctrlKey && !event.shiftKey && !event.altKey && !event.metaKey && shortcutValues().play==='Space' && currentVideo())manualTogglePlay();return;}
    const buttons=[...contextMenuState.menu.querySelectorAll('[role="menuitem"]')],index=buttons.indexOf(document.activeElement);
    if(['ArrowDown','ArrowUp','Home','End','Enter','Escape','Tab'].includes(event.key)){
      event.preventDefault();event.stopImmediatePropagation();
      if(event.key==='Escape'||event.key==='Tab'){closeContextMenu();return;}
      if(event.key==='Enter'){document.activeElement?.click();return;}
      const next=event.key==='Home'?0:event.key==='End'?buttons.length-1:event.key==='ArrowDown'?(index+1)%buttons.length:(index-1+buttons.length)%buttons.length;
      buttons[next]?.focus({preventScroll:true});buttons[next]?.scrollIntoView({block:'nearest'});return;
    }
    event.stopImmediatePropagation();return;
  }
  if(event.key==='Enter' && event.target.matches('[data-context-trigger]')){event.preventDefault();event.stopImmediatePropagation();event.target.click();return;}
  if((event.key==='ContextMenu' || event.code==='ContextMenu' || (event.shiftKey&&event.key==='F10'))&&!contextEditable(event.target)){
    const record=contextRecord(event.target);if(!record)return;event.preventDefault();event.stopImmediatePropagation();showContextMenu(record,event.target);
  }
},true);
document.addEventListener('click',event=>{
  const trigger=event.target.closest('[data-context-trigger]');if(!trigger)return;
  event.preventDefault();event.stopImmediatePropagation();const record=contextRecord(trigger);if(record)showContextMenu(record,trigger);
},true);
window.addEventListener('resize',positionContextMenu);
window.addEventListener('blur',()=>closeContextMenu(false));
function installContextTriggers(){
  for(const element of document.querySelectorAll('[data-virtual-index],[data-clip-id],[data-final-render-id],[data-project-id],[data-event-time],#trim,#player')){
    if(!contextRecord(element) || element.querySelector('[data-context-trigger]') || (element===player && player.parentElement.querySelector('[data-context-preview]')))continue;
    const existing=element.querySelector('[data-export-clip]');
    if(existing){existing.dataset.contextTrigger='1';existing.setAttribute('aria-label','Clip actions');existing.setAttribute('aria-haspopup','menu');continue;}
    const trigger=document.createElement(element.matches('button')?'span':'button');if(trigger.tagName==='BUTTON')trigger.type='button';else{trigger.setAttribute('role','button');trigger.tabIndex=0;}trigger.className='context-trigger';trigger.dataset.contextTrigger='1';trigger.textContent='⋯';trigger.setAttribute('aria-label',`${contextRecord(element).kind} actions`);trigger.setAttribute('aria-haspopup','menu');trigger.setAttribute('aria-expanded','false');
    if(element.matches('[data-event-time]'))trigger.classList.add('event-context-trigger');
    if(element.tagName==='TR'){const cell=element.querySelector('.actions-cell') || element.lastElementChild;if(cell)cell.append(trigger);}else if(element===player){player.parentElement.append(trigger);trigger.dataset.contextPreview='1';}else element.append(trigger);
    if(!element.hasAttribute('tabindex') && !element.matches('button'))element.tabIndex=0;
  }
}
let contextTriggersScheduled=false;
const contextTriggerObserver=new MutationObserver(()=>{
  if(contextTriggersScheduled)return;contextTriggersScheduled=true;requestAnimationFrame(()=>{contextTriggersScheduled=false;installContextTriggers();});
});
contextTriggerObserver.observe(document.getElementById('app'),{childList:true,subtree:true});
installContextTriggers();
