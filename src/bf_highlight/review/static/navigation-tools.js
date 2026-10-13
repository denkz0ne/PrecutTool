/* Source-frame gestures and a geometry-only timeline viewport. */
let previewGesture=null, frameKeyHold=null;
function stopPreviewGesture(){
  if(!previewGesture)return;
  const gesture=previewGesture;previewGesture=null;clearTimeout(gesture.timer);clearInterval(gesture.interval);
  if(player.hasPointerCapture(gesture.id))player.releasePointerCapture(gesture.id);
}
function stopFrameKeyHold(){if(frameKeyHold){clearInterval(frameKeyHold.interval);frameKeyHold=null;}}
function stopNavigationHolds(){stopPreviewGesture();stopFrameKeyHold();}
function stepSourceFrame(direction){
  if(!currentVideo() || currentVideo().missing)return;
  player.pause();clipEndStopArmed=false;
  const step=frameStep(), frame=Math.floor(Number(player.currentTime || 0)/step+.001);
  player.currentTime=clampTime((frame+direction)*step);renderTimeline();
}
player.tabIndex=0;
player.addEventListener('pointerdown',event=>{
  if(![0,2].includes(event.button) || !currentVideo() || currentVideo().missing)return;
  const prefs=navigationValues();
  if(event.button===2 && prefs.preview_right_click_action==='context_menu')return;
  if(event.button===0 && !prefs.preview_click_play_pause && !prefs.preview_mouse_frame_hold_enabled)return;
  event.preventDefault();stopNavigationHolds();
  player.focus({preventScroll:true});
  const gesture={id:event.pointerId,button:event.button,source:currentSource,wasPlaying:!player.paused,held:false,timer:null,interval:null};previewGesture=gesture;
  player.setPointerCapture(event.pointerId);
  if(gesture.wasPlaying && (prefs.preview_click_play_pause || event.button===2))player.pause();
  if(event.button===2)stepSourceFrame(-1);
  if(!prefs.preview_mouse_frame_hold_enabled)return;
  gesture.timer=setTimeout(()=>{
    if(previewGesture!==gesture || currentSource!==gesture.source){stopPreviewGesture();return;}
    gesture.held=true;stepSourceFrame(gesture.button===0?1:-1);
    gesture.interval=setInterval(()=>stepSourceFrame(gesture.button===0?1:-1),prefs.preview_mouse_frame_interval_ms);
  },prefs.preview_mouse_hold_delay_ms);
});
player.addEventListener('pointerup',event=>{
  if(!previewGesture || previewGesture.id!==event.pointerId)return;
  const toggle=navigationValues().preview_click_play_pause&&previewGesture.button===0&&!previewGesture.held&&!previewGesture.wasPlaying;
  event.preventDefault();stopPreviewGesture();if(toggle)manualTogglePlay();
});
player.addEventListener('pointercancel',stopPreviewGesture);
player.addEventListener('lostpointercapture',stopPreviewGesture);
player.addEventListener('click',event=>{event.preventDefault();event.stopImmediatePropagation();});
document.addEventListener('keydown',event=>{
  if(event.key==='Escape'){stopNavigationHolds();return;}
  if(desktopWorkspace!=='review' || contextMenuState || isTextEntry(event.target) || event.target.closest('dialog,[role="dialog"],[role="menu"],[data-capturing]'))return;
  const chord=shortcutChord(event), values=shortcutValues();
  const direction=chord && chord===values.frameLeft?-1:chord && chord===values.frameRight?1:0;
  if(!direction){if(frameKeyHold && event.code!==frameKeyHold.code && !event.repeat)stopFrameKeyHold();return;}
  event.preventDefault();event.stopImmediatePropagation();
  if(event.repeat || frameKeyHold?.code===event.code)return;
  stopNavigationHolds();stepSourceFrame(direction);
  if(navigationValues().preview_keyboard_frame_repeat_enabled)frameKeyHold={code:event.code,interval:setInterval(()=>stepSourceFrame(direction),navigationValues().preview_keyboard_frame_interval_ms)};
},true);
document.addEventListener('keyup',event=>{if(frameKeyHold?.code===event.code || /^(Control|Alt|Shift|Meta)/.test(event.code))stopFrameKeyHold();},true);
document.addEventListener('focusin',event=>{if(isTextEntry(event.target) || event.target.closest('dialog,[role="dialog"],[data-capturing]'))stopNavigationHolds();});
window.addEventListener('blur',stopNavigationHolds);
document.addEventListener('visibilitychange',()=>{if(document.hidden)stopNavigationHolds();});
const menuBeforeNavigation=showContextMenu;
showContextMenu=function(...args){stopNavigationHolds();return menuBeforeNavigation(...args);};

const timelineViewport=document.createElement('div');timelineViewport.id='timelineViewport';timelineViewport.className='timeline-viewport';
trim.before(timelineViewport);timelineViewport.append(trim);
const timelineZoomControls=document.createElement('div');timelineZoomControls.className='timeline-zoom-controls';
timelineZoomControls.innerHTML='<button id="timelineZoomOut" aria-label="Zoom timeline out" title="Zoom out">−</button><button id="timelineZoomIn" aria-label="Zoom timeline in" title="Zoom in">+</button><button id="timelineFit" title="Fit whole source in view">Fit</button>';
rangeBar.append(timelineZoomControls);
let timelineZoom=1, zoomSource=null, zoomWorkspace=null, lastTimelineTime=NaN;
function maxTimelineZoom(){return Math.max(1,Math.min(4096,8388608/Math.max(1,timelineViewport.clientWidth),durationLimit()/Math.max(frameStep()*2,0.001)));}
function syncTimelineWidth(){
  const width=timelineViewport.clientWidth;if(!width)return;
  timelineZoom=Math.max(1,Math.min(maxTimelineZoom(),timelineZoom));
  const pixels=width*timelineZoom;if(Math.abs(trim.getBoundingClientRect().width-pixels)>.1)trim.style.width=`${pixels}px`;
}
function updateTimelineZoomControls(){
  const available=Boolean(currentVideo() && durationLimit()>0);
  document.getElementById('timelineZoomIn').disabled=!available || timelineZoom>=maxTimelineZoom();
  document.getElementById('timelineZoomOut').disabled=!available || timelineZoom<=1;
  document.getElementById('timelineFit').disabled=!available;
}
function zoomTimeline(factor,clientX){
  if(!currentVideo() || clipDrag || isScrubbingTimeline || activeHandle || draftAnchor!==null)return;
  const view=timelineViewport.getBoundingClientRect(), cursor=(Number(player.currentTime)||0)/Math.max(frameStep(),durationLimit())*trim.getBoundingClientRect().width-timelineViewport.scrollLeft;
  const anchor=clientX===undefined?(cursor>=0&&cursor<=view.width?cursor:view.width/2):Math.max(0,Math.min(view.width,clientX-view.left));
  const ratio=(timelineViewport.scrollLeft+anchor)/Math.max(1,trim.getBoundingClientRect().width);
  timelineZoom=Math.max(1,Math.min(maxTimelineZoom(),timelineZoom*factor));syncTimelineWidth();
  timelineViewport.scrollLeft=Math.max(0,ratio*trim.getBoundingClientRect().width-anchor);
  lastTimelineTime=Number(player.currentTime)||0;
  renderTimeline();
}
function fitTimeline(){timelineZoom=1;syncTimelineWidth();timelineViewport.scrollLeft=0;renderTimeline();}
document.getElementById('timelineZoomIn').onclick=()=>zoomTimeline(navigationValues().timeline_button_zoom_factor);
document.getElementById('timelineZoomOut').onclick=()=>zoomTimeline(1/navigationValues().timeline_button_zoom_factor);
document.getElementById('timelineFit').onclick=fitTimeline;
timelineViewport.addEventListener('wheel',event=>{
  if(!navigationValues().timeline_wheel_zoom_enabled || !event.deltaY || !currentVideo())return;
  event.preventDefault();const delta=event.deltaY*(event.deltaMode===1?16:event.deltaMode===2?timelineViewport.clientHeight:1);
  zoomTimeline(Math.exp(-Math.max(-500,Math.min(500,delta))*navigationValues().timeline_wheel_zoom_sensitivity*(navigationValues().timeline_wheel_zoom_inverted?-1:1)),event.clientX);
},{passive:false});
renderTimeRuler=function(){
  const width=trim.getBoundingClientRect().width, viewWidth=timelineViewport.clientWidth, limit=Math.max(durationLimit(),frameStep());
  timeRuler.replaceChildren();if(!width || !viewWidth)return;
  const required=limit/width*navigationValues().timeline_ruler_min_tick_spacing*desktopScale(), magnitude=10**Math.floor(Math.log10(Math.max(required,.000001)));
  let step=[1,2,5,10].map(value=>value*magnitude).find(value=>value>=required) || magnitude*10;
  step=Math.max(frameStep(),Math.ceil(step/frameStep()-1e-7)*frameStep());
  const first=Math.max(0,Math.floor(timelineViewport.scrollLeft/width*limit/step)-1), last=Math.min(Math.ceil(limit/step),Math.ceil((timelineViewport.scrollLeft+viewWidth)/width*limit/step)+1);
  for(let index=first;index<=last;index++){
    const time=index*step;if(time>limit+.000001)break;
    const tick=document.createElement('div');tick.className='time-tick';tick.style.left=percent(time);
    const label=document.createElement('span');label.textContent=step<1?`${Math.floor(time/60)}:${(time%60).toFixed(3).padStart(6,'0')}`:formatShortTime(time);tick.append(label);timeRuler.append(tick);
  }
};
const timelineBeforeNavigation=renderTimeline;
renderTimeline=function(){
  if(zoomSource!==currentSource || zoomWorkspace!==desktopWorkspace){
    stopNavigationHolds();if(zoomSource!==currentSource){timelineZoom=1;timelineViewport.scrollLeft=0;lastTimelineTime=NaN;}
    zoomSource=currentSource;zoomWorkspace=desktopWorkspace;
  }
  syncTimelineWidth();timelineBeforeNavigation();
  const time=Number(player.currentTime)||0;
  if(navigationValues().timeline_follow_paused_playhead && time!==lastTimelineTime && player.paused && timelineZoom>1 && !clipDrag && !activeHandle && !isScrubbingTimeline && draftAnchor===null){
    const x=time/Math.max(frameStep(),durationLimit())*trim.getBoundingClientRect().width;
    if(x<timelineViewport.scrollLeft || x>timelineViewport.scrollLeft+timelineViewport.clientWidth)timelineViewport.scrollLeft=Math.max(0,x-timelineViewport.clientWidth/2);
  }
  lastTimelineTime=time;renderTimeRuler();updateTimelineZoomControls();
};
timelineViewport.addEventListener('scroll',renderTimeRuler,{passive:true});
new ResizeObserver(()=>{syncTimelineWidth();renderTimeRuler();updateTimelineZoomControls();}).observe(timelineViewport);
shortcutCommands.push(['timelineZoomIn','Editing','Zoom timeline in','',()=>zoomTimeline(navigationValues().timeline_button_zoom_factor)],['timelineZoomOut','Editing','Zoom timeline out','',()=>zoomTimeline(1/navigationValues().timeline_button_zoom_factor)],['timelineFit','Editing','Fit timeline to view','',fitTimeline]);
for(const [command,direction] of [['frameLeft',-1],['frameRight',1]]){
  const binding=shortcutCommands.find(item=>item[0]===command);binding[2]=`${direction<0?'Previous':'Next'} source frame / hold`;binding[4]=()=>stepSourceFrame(direction);
}
document.getElementById('frameBack').onclick=()=>stepSourceFrame(-1);
document.getElementById('frameForward').onclick=()=>stepSourceFrame(1);
renderTimeline();
