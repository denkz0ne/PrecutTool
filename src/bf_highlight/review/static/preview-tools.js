/* Spatial zoom for the preview player. */
const previewViewport = document.getElementById('previewViewport');
const previewPicture = document.getElementById('previewPicture');
const previewSelection = document.getElementById('previewSelection');
const maxPreviewZoom = 8;
const previewDragThreshold = 2;
let previewZoom = {scale: 1, x: .5, y: .5};
let previewGesture = null;

function fitPreviewPicture() {
  const {width, height} = previewViewport.getBoundingClientRect();
  if (!width || !height) return;
  const aspect = player.videoWidth && player.videoHeight ? player.videoWidth / player.videoHeight : width / height;
  previewPicture.style.width = Math.min(1, height * aspect / width) * 100 + '%';
  previewPicture.style.height = Math.min(1, width / aspect / height) * 100 + '%';
  player.dispatchEvent(new Event('previewgeometrychange'));
}

function clampPreviewCenter(scale, x, y) {
  const edge = .5 / scale;
  return {
    scale,
    x: Math.max(edge, Math.min(1 - edge, x)),
    y: Math.max(edge, Math.min(1 - edge, y)),
  };
}

function setPreviewZoom(scale, x, y) {
  previewZoom = clampPreviewCenter(scale, x, y);
  if (scale === 1) {
    player.style.removeProperty('transform');
  } else {
    const offsetX = (.5 - scale * previewZoom.x) * 100;
    const offsetY = (.5 - scale * previewZoom.y) * 100;
    player.style.transform = 'translate(' + offsetX + '%, ' + offsetY + '%) scale(' + scale + ')';
  }
  previewPicture.classList.toggle('is-zoomed', scale > 1);
  player.dispatchEvent(new Event('previewgeometrychange'));
}

function stopPreviewGesture() {
  if (!previewGesture) return;
  const {id} = previewGesture;
  previewGesture = null;
  previewSelection.hidden = true;
  previewPicture.classList.remove('is-panning');
  if (previewPicture.hasPointerCapture(id)) previewPicture.releasePointerCapture(id);
}

function resetPreviewZoom() {
  stopPreviewGesture();
  setPreviewZoom(1, .5, .5);
}

function previewSelectionBox(gesture, event) {
  const rect = previewPicture.getBoundingClientRect();
  if (!rect.width || !rect.height) return null;
  const x1 = Math.max(0, Math.min(1, (gesture.startX - rect.left) / rect.width));
  const y1 = Math.max(0, Math.min(1, (gesture.startY - rect.top) / rect.height));
  const x2 = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width));
  const y2 = Math.max(0, Math.min(1, (event.clientY - rect.top) / rect.height));
  return {left: Math.min(x1, x2), top: Math.min(y1, y2), width: Math.abs(x2 - x1), height: Math.abs(y2 - y1)};
}

function applyPreviewSelection(box) {
  if (!box) return;
  const span = Math.max(box.width, box.height);
  if (!span) return;
  setPreviewZoom(Math.min(maxPreviewZoom, 1 / span),
    box.left + box.width / 2, box.top + box.height / 2);
}

function updatePreviewGesture(event) {
  const gesture = previewGesture;
  if (!gesture || gesture.id !== event.pointerId) return;
  const dx = event.clientX - gesture.startX, dy = event.clientY - gesture.startY;
  if (Math.hypot(dx, dy) >= previewDragThreshold) gesture.dragged = true;
  if (!gesture.dragged) return;
  if (gesture.zoom.scale > 1) {
    const rect = previewPicture.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    previewPicture.classList.add('is-panning');
    setPreviewZoom(gesture.zoom.scale,
      gesture.zoom.x - dx / (rect.width * gesture.zoom.scale),
      gesture.zoom.y - dy / (rect.height * gesture.zoom.scale));
    return;
  }
  const box = previewSelectionBox(gesture, event);
  previewSelection.hidden = !box;
  if (!box) return;
  for (const [name, value] of Object.entries(box)) previewSelection.style[name] = value * 100 + '%';
}

previewPicture.addEventListener('pointerdown', event => {
  const video = currentVideo();
  if (event.button !== 0 || !video || video.missing || !player.videoWidth) return;
  event.preventDefault();
  stopNavigationHolds();
  player.focus({preventScroll: true});
  previewGesture = {
    id: event.pointerId, startX: event.clientX, startY: event.clientY, dragged: false, zoom: previewZoom,
  };
  previewPicture.setPointerCapture(event.pointerId);
});
previewPicture.addEventListener('pointermove', updatePreviewGesture);
previewPicture.addEventListener('pointerup', event => {
  const gesture = previewGesture;
  if (!gesture || gesture.id !== event.pointerId) return;
  event.preventDefault();
  updatePreviewGesture(event);
  if (gesture.dragged && gesture.zoom.scale === 1) {
    applyPreviewSelection(previewSelectionBox(gesture, event));
  } else if (!gesture.dragged && navigationValues().preview_click_play_pause) {
    manualTogglePlay();
  }
  stopPreviewGesture();
});
previewPicture.addEventListener('pointercancel', stopPreviewGesture);
previewPicture.addEventListener('lostpointercapture', stopPreviewGesture);
previewPicture.addEventListener('click', event => { event.preventDefault(); event.stopPropagation(); });
previewViewport.addEventListener('pointerdown', event => {
  if (event.button === 2) { event.preventDefault(); resetPreviewZoom(); }
});
for (const event of ['emptied', 'loadedmetadata']) {
  player.addEventListener(event, () => { resetPreviewZoom(); fitPreviewPicture(); });
}
new ResizeObserver(fitPreviewPicture).observe(previewViewport);
