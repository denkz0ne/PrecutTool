/* Lower Review pane: stable filmstrip geometry, separate scroll row, accessible split. */
const reviewWorkarea=document.querySelector('.workarea');
const reviewTimeline=document.querySelector('.timeline');
const reviewClipPane=document.querySelector('.review-clips');
const thumbnailBeforePanel=Math.max(18,trim.getBoundingClientRect().height-2.66667*12*desktopScale());
const reviewLowerPanel=document.createElement('section');reviewLowerPanel.id='reviewLowerPanel';
reviewLowerPanel.setAttribute('aria-label','Timeline and clips');
reviewTimeline.before(reviewLowerPanel);
const reviewPanelDivider=document.createElement('div');reviewPanelDivider.id='reviewPanelDivider';
reviewPanelDivider.tabIndex=0;reviewPanelDivider.setAttribute('role','separator');
reviewPanelDivider.setAttribute('aria-orientation','horizontal');reviewPanelDivider.setAttribute('aria-label','Resize timeline and clips panel');
reviewPanelDivider.title='Drag to resize timeline and clips; arrows resize; double-click or Home resets';
const timelineBottomScroll=document.createElement('div');timelineBottomScroll.id='timelineBottomScroll';timelineBottomScroll.tabIndex=0;
timelineBottomScroll.setAttribute('aria-label','Scroll source timeline');
const timelineScrollExtent=document.createElement('div');timelineBottomScroll.append(timelineScrollExtent);
reviewLowerPanel.append(reviewPanelDivider,reviewTimeline,reviewClipPane,timelineBottomScroll);
// Capture the unzoomed pre-layout content height in logical pixels. Native scrollbar
// consumes client height, but must never consume filmstrip height in this layout.
const stripBeforePanel=document.querySelector('.frame-strip');
let timelineThumbnailBaseline=thumbnailBeforePanel;
let panelBaselineLogical=timelineThumbnailBaseline/desktopScale(),panelResize=null,clipPanelResize=null;
let scrollSyncing=false;
function syncBottomTimelineScroll(){
 const width=trim.getBoundingClientRect().width;
 timelineScrollExtent.style.width=`${width}px`;
 if(!scrollSyncing){scrollSyncing=true;timelineBottomScroll.scrollLeft=timelineViewport.scrollLeft;scrollSyncing=false;}
}
timelineViewport.addEventListener('scroll',syncBottomTimelineScroll,{passive:true});
timelineBottomScroll.addEventListener('scroll',()=>{
 if(scrollSyncing)return;scrollSyncing=true;timelineViewport.scrollLeft=timelineBottomScroll.scrollLeft;scrollSyncing=false;
},{passive:true});
function applyReviewPanelLayout(){
 if(desktopWorkspace!=='review')return;
 const scale=desktopScale();timelineThumbnailBaseline=panelBaselineLogical*scale;
 // Use px converted by the scale here, since the filmstrip baseline came from a
 // measured source layout, independent of browser/page zoom.
 const defaultThumb=panelBaselineLogical*1.1;
 const desiredThumb=Number.isFinite(desktopProfile.timelineThumbnailHeight)?Math.max(defaultThumb,desktopProfile.timelineThumbnailHeight):defaultThumb;
 const area=reviewWorkarea.clientHeight;
 const header=document.querySelector('.toolbar')?.getBoundingClientRect().height||42*scale;
 const flags=document.querySelector('.review-action-strip')?.getBoundingClientRect().height||36*scale;
 const available=Math.max(1,area-header-flags);
 const previewMinimum=100*scale;
 const overhead=(.5+1.75+2.8+2.66667+1.5)*12*scale;
 const maxThumb=Math.max(12*scale,available-previewMinimum-48*scale-overhead);
 const thumbPixels=Math.min(desiredThumb*scale,maxThumb);
 reviewLowerPanel.style.setProperty('--timeline-thumbnail-height',`${thumbPixels}px`);
 const fixed=overhead+thumbPixels;
 const minimum=Math.min(fixed+48*scale,Math.max(fixed,available-previewMinimum));
 const maximum=Math.max(minimum,available-previewMinimum);
 const desired=Number.isFinite(desktopProfile.lowerPaneHeight)?desktopProfile.lowerPaneHeight*scale:fixed+(desktopProfile.clipHeight||240)*scale;
 const height=Math.max(minimum,Math.min(maximum,desired));
 reviewWorkarea.style.setProperty('--review-lower-height',`${height}px`);
 reviewPanelDivider.setAttribute('aria-valuemin',String(Math.round(minimum)));
 reviewPanelDivider.setAttribute('aria-valuemax',String(Math.round(maximum)));
 reviewPanelDivider.setAttribute('aria-valuenow',String(Math.round(height)));
 syncBottomTimelineScroll();
}
function setReviewPanelHeight(height){
 stopNavigationHolds();desktopProfile.lowerPaneHeight=height/desktopScale();applyReviewPanelLayout();
}
function resetReviewPanelLayout(){delete desktopProfile.lowerPaneHeight;delete desktopProfile.clipHeight;delete desktopProfile.timelineThumbnailHeight;applyDesktopScale();storeDesktopProfile();}
reviewPanelDivider.onpointerdown=event=>{
 if(event.button!==0)return;event.preventDefault();stopNavigationHolds();
 panelResize={id:event.pointerId,y:event.clientY,height:reviewLowerPanel.getBoundingClientRect().height};reviewPanelDivider.setPointerCapture(event.pointerId);reviewPanelDivider.classList.add('resizing');
};
reviewPanelDivider.onpointermove=event=>{if(panelResize?.id===event.pointerId)setReviewPanelHeight(panelResize.height+panelResize.y-event.clientY);};
function finishPanelResize(){if(!panelResize)return;panelResize=null;reviewPanelDivider.classList.remove('resizing');storeDesktopProfile();}
reviewPanelDivider.onpointerup=finishPanelResize;reviewPanelDivider.onpointercancel=finishPanelResize;reviewPanelDivider.onlostpointercapture=finishPanelResize;
reviewPanelDivider.ondblclick=resetReviewPanelLayout;
reviewPanelDivider.onkeydown=event=>{
 if(event.key==='Home'){event.preventDefault();resetReviewPanelLayout();return;}
 if(!['ArrowUp','ArrowDown'].includes(event.key))return;event.preventDefault();event.stopPropagation();
 setReviewPanelHeight(reviewLowerPanel.getBoundingClientRect().height+(event.key==='ArrowUp'?1:-1)*(event.shiftKey?40:12)*desktopScale());storeDesktopProfile();
};
// The older divider redistributes space inside the lower pane; it does not move
// the upper preview split. Explicit resizing can grow the strip, zoom never does.
const oldClipDivider=reviewClipPane.querySelector('.clip-resizer');
function resizeFilmstrip(height){
 const scale=desktopScale(),max=Math.max(panelBaselineLogical*1.1,(reviewLowerPanel.clientHeight-reviewClipPane.clientHeight)/scale+reviewClipPane.clientHeight/scale-48-110);
 desktopProfile.timelineThumbnailHeight=Math.max(panelBaselineLogical*1.1,Math.min(max,height));applyReviewPanelLayout();
}
oldClipDivider.onpointerdown=event=>{
 if(event.button!==0)return;event.preventDefault();stopNavigationHolds();
 desktopProfile.lowerPaneHeight=reviewLowerPanel.clientHeight/desktopScale();
 clipPanelResize={id:event.pointerId,y:event.clientY,height:document.querySelector('.frame-strip').getBoundingClientRect().height/desktopScale()};oldClipDivider.setPointerCapture(event.pointerId);
};
oldClipDivider.onpointermove=event=>{if(clipPanelResize?.id===event.pointerId)resizeFilmstrip(clipPanelResize.height+(event.clientY-clipPanelResize.y)/desktopScale());};
const finishClipPanelResize=()=>{clipPanelResize=null;storeDesktopProfile();};
oldClipDivider.onpointerup=finishClipPanelResize;oldClipDivider.onpointercancel=finishClipPanelResize;oldClipDivider.onlostpointercapture=finishClipPanelResize;
oldClipDivider.onkeydown=event=>{
 if(!['ArrowUp','ArrowDown'].includes(event.key))return;event.preventDefault();event.stopPropagation();desktopProfile.lowerPaneHeight=reviewLowerPanel.clientHeight/desktopScale();
 resizeFilmstrip(document.querySelector('.frame-strip').getBoundingClientRect().height/desktopScale()+(event.key==='ArrowDown'?12:-12));storeDesktopProfile();
};
const scaleBeforePanel=applyDesktopScale;
applyDesktopScale=function(...args){scaleBeforePanel(...args);applyReviewPanelLayout();};
const renderBeforePanel=renderTimeline;
renderTimeline=function(...args){renderBeforePanel(...args);applyReviewPanelLayout();};
new ResizeObserver(()=>{applyReviewPanelLayout();syncBottomTimelineScroll();}).observe(reviewWorkarea);
new ResizeObserver(syncBottomTimelineScroll).observe(trim);
applyReviewPanelLayout();
