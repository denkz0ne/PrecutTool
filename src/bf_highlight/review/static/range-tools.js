/* Explicit draft range: existing clips remain untouched until a new clip is saved. */
let draftRange = false, draftAnchor = null, previousRangeClip = null;
let draftProject = null, draftSource = null;
const rangeBar = document.createElement('div');
rangeBar.className = 'range-toolbar';
rangeBar.innerHTML = '<button id="selectNewRange">Select range</button><span id="rangeHint">Drag clip edges to trim. Select range to create a new clip.</span><button id="createRangeClip" class="primary" hidden>Create clip</button><button id="cancelRange" hidden>Cancel</button>';
document.querySelector('.timeline-head').after(rangeBar);
const rangeOverlay = document.createElement('div');
rangeOverlay.className = 'draft-range';
trim.append(rangeOverlay);
function updateRangeTools() {
  if (draftRange && (draftProject !== activeProjectId || draftSource !== currentSource)) {
    draftRange = false; draftAnchor = null; previousRangeClip = null;
  }
  window.precutDraftRangeActive = draftRange;
  if(typeof renderReviewStrip==='function')renderReviewStrip();
  trim.classList.toggle('selecting-range', draftRange);
  rangeOverlay.hidden = !draftRange;
  rangeOverlay.style.left = percent(Math.min(workStart, workEnd));
  rangeOverlay.style.width = percent(Math.abs(workEnd - workStart));
  document.getElementById('selectNewRange').hidden = draftRange;
  document.getElementById('createRangeClip').hidden = !draftRange;
  document.getElementById('cancelRange').hidden = !draftRange;
  document.getElementById('rangeHint').textContent = draftRange ? `New range ${formatClipTime(Math.min(workStart, workEnd))} – ${formatClipTime(Math.max(workStart, workEnd))} · Drag timeline or set Start / End, then Create clip.` : 'Drag clip edges to trim. Select range to create a new clip.';
}
function beginNewRange() {
  if (!currentVideo()) return;
  player.pause();
  previousRangeClip = activeId; draftRange = true; window.precutDraftRangeActive = true; activeId = null;
  draftProject = activeProjectId; draftSource = currentSource;
  workStart = clampTime(player.currentTime || 0); workEnd = Math.min(durationLimit(), workStart + 1);
  editorFieldsBeforeRangeTools(null);
  render(); updateRangeTools();
}
function cancelNewRange() {
  draftRange = false; draftAnchor = null;
  const clip = items.find(item => item.id === previousRangeClip);
  if (clip) selectClip(clip.id); else { activeId = null; render(); }
  updateRangeTools();
}
function rangeTime(event) {
  const rect = trim.getBoundingClientRect();
  return clampTime((event.clientX - rect.left) / rect.width * durationLimit());
}
function updateDraftRange(event) {
  const next = rangeTime(event); workStart = Math.min(draftAnchor, next); workEnd = Math.max(draftAnchor, next);
  player.currentTime = next; start.value = workStart.toFixed(3); end.value = workEnd.toFixed(3);
  renderTimeline(); updateRangeTools();
}
trim.addEventListener('pointerdown', event => {
  if (!draftRange || event.button !== 0 || event.target === startHandle || event.target === endHandle) return;
  event.preventDefault(); event.stopImmediatePropagation();
  draftAnchor = rangeTime(event); trim.setPointerCapture(event.pointerId); updateDraftRange(event);
}, true);
trim.addEventListener('pointermove', event => {
  if (draftAnchor === null) return;
  event.stopImmediatePropagation(); updateDraftRange(event);
}, true);
trim.addEventListener('pointerup', event => {
  if (draftAnchor === null) return;
  event.stopImmediatePropagation(); updateDraftRange(event); draftAnchor = null;
  if (trim.hasPointerCapture(event.pointerId)) trim.releasePointerCapture(event.pointerId);
}, true);
trim.addEventListener('pointercancel', () => { draftAnchor = null; });
document.getElementById('selectNewRange').onclick = beginNewRange;
document.getElementById('addTop').onclick = beginNewRange;
document.getElementById('add').onclick = beginNewRange;
const newRangeShortcut = shortcutCommands.find(command => command[0] === 'addClip');
if (newRangeShortcut) newRangeShortcut[4] = beginNewRange;
document.getElementById('cancelRange').onclick = cancelNewRange;
document.getElementById('createRangeClip').onclick = async () => {
  if (Math.abs(workEnd - workStart) < frameStep()) { statusLine.textContent = 'Select at least one source frame.'; return; }
  await addNew(false);
  if (activeItem()) { draftRange = false; updateRangeTools(); }
};
for (const [field, boundary] of [[start, 'start'], [end, 'end']]) field.addEventListener('input', () => {
  if (!draftRange) return;
  if (boundary === 'start') workStart = clampTime(Number(start.value)); else workEnd = clampTime(Number(end.value));
  renderTimeline(); updateRangeTools();
});
const timelineBeforeRangeTools = renderTimeline;
renderTimeline = function () { timelineBeforeRangeTools(); updateRangeTools(); };
const editorFieldsBeforeRangeTools = setEditorFromClip;
setEditorFromClip = function (clip) {
  if (draftRange && !clip) {
    start.value = workStart.toFixed(3); end.value = workEnd.toFixed(3);
    renderStatusButtons(); renderTagBadges();
  } else editorFieldsBeforeRangeTools(clip);
};
const editorBeforeRangeTools = renderEditor;
renderEditor = function () {
  updateRangeTools();
  const metadata = draftRange ? [category.value, statusField.value, tags.value, notes.value] : null;
  editorBeforeRangeTools();
  if (metadata) {
    [category.value, statusField.value, tags.value, notes.value] = metadata;
    start.value = workStart.toFixed(3); end.value = workEnd.toFixed(3);
    renderStatusButtons(); renderTagBadges();
  }
};
const addBeforeRangeTools = addNew;
addNew = async function (...args) {
  await addBeforeRangeTools(...args);
  if (activeItem() && draftRange) { draftRange = false; updateRangeTools(); }
};
const boundaryBeforeRangeTools = setClipBoundary;
setClipBoundary = function (boundary) {
  if (!draftRange) return boundaryBeforeRangeTools(boundary);
  if (boundary === 'start') workStart = clampTime(player.currentTime || 0); else workEnd = clampTime(player.currentTime || 0);
  setEditorFromClip(null); renderTimeline();
};
for (const name of ['selectVideo', 'selectClip']) {
  const original = window[name];
  window[name] = function (...args) { draftRange = false; draftAnchor = null; return original(...args); };
}
document.addEventListener('keydown', event => { if (event.key === 'Escape' && draftRange) { event.preventDefault(); cancelNewRange(); } });
updateRangeTools();
