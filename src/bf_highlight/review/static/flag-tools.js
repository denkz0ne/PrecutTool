/* One review decision strip. Flags are independent of transient batch selection. */
const flagIcons = {
  selected: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 21V3m0 1h14l-3 5 3 5H5" fill="currentColor" stroke="currentColor" stroke-width="1.6"/></svg>',
  rejected: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 21V3m0 1h14l-3 5 3 5H5M3 3l18 18" fill="none" stroke="currentColor" stroke-width="1.8"/></svg>',
  draft: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 21V3m0 1h14l-3 5 3 5H5" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>',
  candidate: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 21V3m0 1h14l-3 5 3 5H5" fill="none" stroke="currentColor" stroke-width="1.6"/><text x="8" y="12" font-size="10" fill="currentColor">?</text></svg>'
};
const flagNames = {selected:'Picked',rejected:'Rejected',draft:'Unflagged',candidate:'Maybe',used:'Picked'};
function reviewFlagMarkup(clip) {
  const state = clip.status === 'used' ? 'selected' : clip.status;
  return `<span class="review-flag-badge ${state}" title="${flagNames[clip.status] || clip.status}" aria-label="${flagNames[clip.status] || clip.status}">${flagIcons[state] || ''}</span>${clip.export_count || clip.status === 'used' ? '<span class="export-history-badge" title="Previously exported; review choice is independent">↗</span>' : ''}`;
}
const reviewStrip = document.createElement('div');
reviewStrip.className='review-action-strip'; reviewStrip.setAttribute('aria-label','Clip review decisions');
reviewStrip.innerHTML='<div class="review-navigation"><button id="reviewPrevious" title="Previous clip">‹</button><button id="reviewNext" title="Next clip">›</button></div><div class="review-flags">'+[['selected','Pick','P'],['rejected','Reject','Shift+X'],['draft','Clear','U'],['candidate','Maybe','M']].map(([state,label,key])=>`<button id="flag-${state}" data-review-flag="${state}" title="${label} (${key})" aria-label="${label} clip">${flagIcons[state]}<span>${label}</span></button>`).join('')+'</div><span id="reviewDecisionSummary" role="status"></span><span class="review-action-spacer"></span>';
document.querySelector('.timeline').before(reviewStrip);
reviewStrip.append(markDoneTop);
statusButtons.closest('.field').classList.add('legacy-status-control');
let flagWritePending = false;
function recordReviewDecision(id, source, status) {
  window.precutReviewDecisionEpoch=(window.precutReviewDecisionEpoch || 0)+1;
  window.precutReviewDecisions ||= new Map();
  window.precutReviewDecisions.set(id,{source,status,epoch:window.precutReviewDecisionEpoch});
}
async function setReviewFlag(state) {
  const clip = activeItem(); if (!clip || flagWritePending || window.precutDraftRangeActive) return;
  flagWritePending=true; renderReviewStrip();
  try {
    const response=await fetch(`/api/highlights/${clip.id}/flag`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({status:state})});
    if(!response.ok)throw new Error(await response.text());
    recordReviewDecision(clip.id,clip.source,state);
    clip.status=state; clip.approved=state==='selected';
    const currentRecord=items.find(item=>item.id===clip.id);
    if(currentRecord){currentRecord.status=state;currentRecord.approved=state==='selected';}
    if(state==='rejected')exportSelection.delete(clip.id);
    if(activeId===clip.id){statusField.value=state;renderStatusButtons();}
    renderVideoList();renderClipList();renderTimeline();rememberReview();
    statusLine.textContent=`${flagNames[state]} · ${clip.category}`;
  } catch(error){statusLine.textContent=`Could not change flag: ${error.message}`;}
  finally {flagWritePending=false;renderReviewStrip();}
}
function renderReviewStrip() {
  const clip=activeItem(), source=currentVideo();
  for(const button of reviewStrip.querySelectorAll('[data-review-flag]')){
    const state=clip?.status==='used'?'selected':clip?.status;
    button.setAttribute('aria-pressed',String(button.dataset.reviewFlag===state));
    button.disabled=!clip || flagWritePending || Boolean(window.precutDraftRangeActive);
  }
  document.getElementById('reviewDecisionSummary').textContent=clip ? `${flagNames[clip.status] || clip.status}${clip.export_count || clip.status==='used' ? ' · Export history retained' : ''}` : 'Select a clip to review';
  const clips=sourceItems(), index=clips.findIndex(item=>item.id===activeId);
  document.getElementById('reviewPrevious').disabled=index<=0;
  document.getElementById('reviewNext').disabled=index<0 || index>=clips.length-1;
  markDoneTop.textContent=source?.review_status==='done'?'✓ Reviewed · Undo':'Mark video reviewed';
}
reviewStrip.querySelectorAll('[data-review-flag]').forEach(button=>{
  button.onpointerdown=event=>{if(event.button===0)event.preventDefault();};
  button.onclick=()=>setReviewFlag(button.dataset.reviewFlag);
});
document.getElementById('reviewPrevious').onclick=()=>navigateReviewClip(-1);
document.getElementById('reviewNext').onclick=()=>navigateReviewClip(1);
const reviewEditorBeforeFlags = renderEditor;
renderEditor=function(){reviewEditorBeforeFlags();renderReviewStrip();};
for(const [name,container] of [['renderClipList',clipList],['renderLibraryClips',videoList]]){
  const original=window[name];
  window[name]=function(){
    original();
    for(const row of container.querySelectorAll('[data-virtual-index]')){
      const clip=virtualListItems.get(container)?.[Number(row.dataset.virtualIndex)];
      const badge=row.querySelector('.pill');
      if(clip && badge)badge.outerHTML=reviewFlagMarkup(clip);
    }
  };
}
for(const [id,state,binding] of [['selectClip','selected','KeyP'],['draft','draft','KeyU'],['candidate','candidate','KeyM']]){
  const command=shortcutCommands.find(command=>command[0]===id);command[3]=binding;command[4]=()=>setReviewFlag(state);
}
shortcutCommands.push(['rejectClip','Editing','Reject clip flag','Shift+KeyX',()=>setReviewFlag('rejected')]);
function renderFlagFilters() {
  for(const button of document.querySelectorAll('[data-filter-state],[data-clip-status-filter]')){
    const state=button.dataset.filterState || button.dataset.clipStatusFilter;
    const name=state==='used'?'Exported':flagNames[state];
    button.innerHTML=`${flagIcons[state==='used'?'selected':state] || ''}<span>${name}</span>`;
    button.title=name;button.setAttribute('aria-label',`Filter ${name}`);
  }
}
renderFlagFilters();
renderReviewStrip();
