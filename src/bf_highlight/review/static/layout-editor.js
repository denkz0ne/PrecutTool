(() => {
  const element = id => document.getElementById(id);
  const dialog = element("layoutEditor");
  const sourceCanvas = element("layoutSource");
  const outputCanvas = element("layoutOutput");
  const blurCanvas = document.createElement("canvas");
  const presetList = element("layoutPresetList");
  const layerList = element("layoutLayerList");
  const status = element("layoutStatus");
  const full = () => ({ x: 0, y: 0, width: 1, height: 1 });
  const makeLayer = (role, name) => ({
    id: crypto.randomUUID(), role, name, fit: "contain", opacity: 1,
    source: full(), destination: full(), sourceAspect: "free", destinationScale: 100, scaleBasis: "source_pixels",
  });
  const makePreset = () => ({
    name: "Portrait", width: 1080, height: 1920, background: "main_blur",
    layers: [makeLayer("main", "MAIN")],
  });
  let presets = [];
  let selected = null;
  let draft = makePreset();
  let layerIndex = 0;
  let frame = null;
  let previewFrame = 0;
  let dirty = false;
  let busy = false;
  let editorActive = false;
  let drawSourceCrop = false;
  const undo = [], redo = [];

  async function request(url, method = "GET", data, signal) {
    const response = await fetch(url, {
      method, signal,
      ...(data ? { headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) } : {}),
    });
    const result = await response.json();
    if (!response.ok) {
      const detail = Array.isArray(result.detail) ? result.detail.map(item => item.msg).join(" ") : result.detail;
      throw new Error(detail || "Layout request failed.");
    }
    return result;
  }

  function sourceSize() {
    const video = currentVideo();
    return { width: frame?.width || player.videoWidth || video?.width || 1920,
      height: frame?.height || player.videoHeight || video?.height || 1080 };
  }

  function sizeBasis(layer) {
    if (layer.fit === "stretch") return { width: draft.width, height: draft.height };
    const size = sourceSize();
    return { width: layer.source.width * size.width, height: layer.source.height * size.height };
  }

  function getScale(layer) {
    const basis = sizeBasis(layer);
    return layer.destination.width * draft.width / basis.width * 100;
  }

  function keepPartVisible(value, size) {
    const visible = Math.min(size, 0.001);
    return Math.max(visible - size, Math.min(1 - visible, value));
  }

  function scaledPosition(position, previousSize, size, keepCenter) {
    if (!keepCenter) return keepPartVisible(position, size);
    const atStart = Math.abs(position) < 1e-8;
    const atEnd = Math.abs(position + previousSize - 1) < 1e-8;
    if (atStart && !atEnd) return 0;
    if (atEnd && !atStart) return 1 - size;
    return keepPartVisible(position + (previousSize - size) / 2, size);
  }

  function updateDestinationFromSource(layer, percentage = layer.destinationScale, keepCenter = true) {
    const old = layer.destination;
    const basis = sizeBasis(layer);
    const scale = Math.max(0.01, Math.min(400, percentage));
    const width = basis.width * scale / (100 * draft.width);
    const height = basis.height * scale / (100 * draft.height);
    layer.destination = {
      x: scaledPosition(old.x, old.width, width, keepCenter),
      y: scaledPosition(old.y, old.height, height, keepCenter),
      width, height,
    };
    layer.destinationScale = scale;
    layer.scaleBasis = "source_pixels";
  }

  function setSourceAspect(layer, value) {
    layer.sourceAspect = value;
    if (value === "free") return;
    const aspect = value.split(":").map(Number).reduce((a, b) => a / b);
    const size = sourceSize();
    const old = layer.source;
    const sourceHeight = old.width * size.width / (aspect * size.height);
    const height = Math.min(sourceHeight, 1);
    const width = Math.min(old.width, height * aspect * size.height / size.width);
    layer.source = {
      x: Math.max(0, Math.min(1 - width, old.x + old.width / 2 - width / 2)),
      y: Math.max(0, Math.min(1 - height, old.y + old.height / 2 - height / 2)),
      width, height,
    };
    updateDestinationFromSource(layer);
  }

  function choose(record) {
    drawSourceCrop = false;
    undo.length = 0;
    redo.length = 0;
    selected = record || null;
    draft = record ? structuredClone(record.preset) : makePreset();
    layerIndex = 0;
    for (const layer of draft.layers) {
      layer.sourceAspect ||= "free";
      if (!record) updateDestinationFromSource(layer);
      else if (!layer.scaleBasis) layer.destinationScale = Math.max(0.01, Math.min(400, getScale(layer)));
    }
    dirty = false;
    renderFields();
    schedulePreview();
  }

  async function loadPresets(id) {
    presets = await request("/api/layouts");
    presetList.replaceChildren(new Option("New layout", ""));
    presets.forEach(record => presetList.add(new Option(record.preset.name, record.id)));
    presetList.value = id || "";
    choose(presets.find(record => record.id === id));
  }

  function renderSizeFields(layer = draft.layers[layerIndex]) {
    const format = value => Number(value.toFixed(2));
    element("layoutScale").value = format(getScale(layer));
    element("layoutLayerWidth").value = format(layer.destination.width * draft.width);
    element("layoutLayerHeight").value = format(layer.destination.height * draft.height);
    element("layoutSizeBasis").textContent = layer.fit === "stretch"
      ? "100% fills the export canvas. Width and height stay linked."
      : "100% uses one output pixel per source pixel. Width and height stay linked.";
  }

  function renderFields(refreshStack = true) {
    element("layoutDrawCrop").setAttribute("aria-pressed", String(drawSourceCrop));
    const layer = draft.layers[layerIndex];
    element("layoutName").value = draft.name;
    element("layoutWidth").value = draft.width;
    element("layoutHeight").value = draft.height;
    element("layoutBackground").value = draft.background;
    const size = sourceSize();
    element("layoutSourceWidth").value = Number((layer.source.width * size.width).toFixed(2));
    element("layoutSourceHeight").value = Number((layer.source.height * size.height).toFixed(2));
    const center = handlePoint(layer.source, 0, 0);
    element("layoutSourceCenterX").value = Number((center.x * size.width).toFixed(2));
    element("layoutSourceCenterY").value = Number((center.y * size.height).toFixed(2));
    element("layoutSourceControls").disabled = busy || !!layer.locked;
    element("layoutLayerControls").disabled = busy || !!layer.locked;
    element("layoutFit").value = layer.fit;
    element("layoutOpacity").value = layer.opacity;
    renderSizeFields(layer);
    if (refreshStack) renderLayerStack();
    else updateLayerSelection();
    for (const button of document.querySelectorAll("[data-layout-aspect]"))
      button.setAttribute("aria-pressed", String(button.dataset.layoutAspect === (layer.sourceAspect || "free")));
    updateHistoryButtons();
    element("layoutArchive").disabled = busy || !selected;
    element("layoutSave").disabled = busy;
    element("layoutAdd").disabled = draft.layers.length >= 12;
    element("layoutBack").disabled = busy || layer.locked || layerIndex === 0;
    element("layoutFront").disabled = busy || layer.locked || layerIndex === draft.layers.length - 1;
    const portrait = draft.height >= draft.width;
    element("layoutPortrait").setAttribute("aria-pressed", String(portrait));
    element("layoutLandscape").setAttribute("aria-pressed", String(!portrait));
  }

  function drawVideo(context, source, destination, xScale, yScale, fit = "stretch", anchor = [0.5, 0.5]) {
    if (!frame) return;
    let sx = source.x * frame.width, sy = source.y * frame.height;
    let sw = source.width * frame.width, sh = source.height * frame.height;
    const dx = destination.x * xScale, dy = destination.y * yScale;
    const dw = destination.width * xScale, dh = destination.height * yScale;
    if (fit === "contain") {
      const scale = Math.min(dw / sw, dh / sh), w = sw * scale, h = sh * scale;
      context.drawImage(frame, sx, sy, sw, sh, dx + (dw - w) * anchor[0], dy + (dh - h) * anchor[1], w, h);
      return;
    }
    if (fit === "cover") {
      const targetAspect = dw / dh, sourceAspect = sw / sh;
      if (sourceAspect > targetAspect) { const nw = sh * targetAspect; sx += (sw - nw) * anchor[0]; sw = nw; }
      else { const nh = sw / targetAspect; sy += (sh - nh) * anchor[1]; sh = nh; }
    }
    context.drawImage(frame, sx, sy, sw, sh, dx, dy, dw, dh);
  }

  const resizeHandles = [
    [-1, -1, "nwse"], [0, -1, "ns"], [1, -1, "nesw"],
    [-1, 0, "ew"],                   [1, 0, "ew"],
    [-1, 1, "nesw"], [0, 1, "ns"],   [1, 1, "nwse"],
  ];

  function handlePoint(rect, horizontal, vertical) {
    // Put the controls on the visible portion when the true edge lies outside the canvas.
    const left = Math.max(0, rect.x), top = Math.max(0, rect.y);
    const right = Math.min(1, rect.x + rect.width), bottom = Math.min(1, rect.y + rect.height);
    return { x: left + (right - left) * (horizontal + 1) / 2,
      y: top + (bottom - top) * (vertical + 1) / 2 };
  }

  function outline(context, rect, w, h, showHandles) {
    context.strokeStyle = "#5bc8ff";
    context.lineWidth = 2;
    context.strokeRect(rect.x * w, rect.y * h, rect.width * w, rect.height * h);
    if (!showHandles) return;
    context.fillStyle = "#5bc8ff";
    for (const [horizontal, vertical] of resizeHandles) {
      const point = handlePoint(rect, horizontal, vertical);
      context.fillRect(point.x * w - 4, point.y * h - 4, 8, 8);
    }
  }

  function resizeHandleAt(rect, point, bounds) {
    let best = null, nearest = 10;
    for (const handle of resizeHandles) {
      const target = handlePoint(rect, handle[0], handle[1]);
      if (target.x < 0 || target.x > 1 || target.y < 0 || target.y > 1) continue;
      const distance = Math.hypot((point.x - target.x) * bounds.width, (point.y - target.y) * bounds.height);
      if (distance < nearest) {
        best = handle;
        nearest = distance;
      }
    }
    return best;
  }

  function resizeFromHandle(rect, handle, dx, dy, bounds, key, layer) {
    const [horizontal, vertical] = handle;
    const pinX = rect.x + rect.width * (1 - horizontal) / 2;
    const pinY = rect.y + rect.height * (1 - vertical) / 2;
    const limitX = horizontal < 0 ? pinX : horizontal > 0 ? 1 - pinX : 2 * Math.min(pinX, 1 - pinX);
    const limitY = vertical < 0 ? pinY : vertical > 0 ? 1 - pinY : 2 * Math.min(pinY, 1 - pinY);
    const requestedWidth = rect.width + horizontal * dx;
    const requestedHeight = rect.height + vertical * dy;
    const locked = key === "destination" || (layer.sourceAspect && layer.sourceAspect !== "free");
    let width, height;
    if (locked) {
      let factor;
      if (horizontal && vertical) {
        const w = rect.width * bounds.width, h = rect.height * bounds.height;
        factor = (requestedWidth * bounds.width * w + requestedHeight * bounds.height * h) / (w * w + h * h);
      } else {
        factor = horizontal ? requestedWidth / rect.width : requestedHeight / rect.height;
      }
      const baseline = sizeBasis(layer);
      const maximum = key === "source" ? Math.min(limitX / rect.width, limitY / rect.height)
        : Math.min(4 * baseline.width / (rect.width * draft.width),
                   2048 / rect.width, 2048 / rect.height);
      const minimum = key === "source" ? Math.min(maximum, Math.max(0.001 / rect.width, 0.001 / rect.height))
        : Math.min(maximum, 0.0001 * baseline.width / (rect.width * draft.width));
      factor = Math.max(minimum, Math.min(maximum, factor));
      width = rect.width * factor;
      height = rect.height * factor;
    } else {
      width = horizontal ? Math.max(Math.min(0.001, limitX), Math.min(limitX, requestedWidth)) : rect.width;
      height = vertical ? Math.max(Math.min(0.001, limitY), Math.min(limitY, requestedHeight)) : rect.height;
    }
    const x = pinX - width * (1 - horizontal) / 2;
    const y = pinY - height * (1 - vertical) / 2;
    // Keep the resize pivot even if the growing part crosses the frame.
    if (key === "destination" && (x >= 1 || y >= 1 || x + width <= 0 || y + height <= 0)) return null;
    return { x: key === "source" ? Math.max(0, x) : x,
      y: key === "source" ? Math.max(0, y) : y, width, height };
  }

  function drawSource() {
    const context = sourceCanvas.getContext("2d");
    context.clearRect(0, 0, sourceCanvas.width, sourceCanvas.height);
    if (frame) context.drawImage(frame, 0, 0, sourceCanvas.width, sourceCanvas.height);
    const layer = draft.layers[layerIndex];
    outline(context, layer.source, sourceCanvas.width, sourceCanvas.height, !layer.locked);
  }

  function drawBackground(context, source, width, height, blur) {
    if (!blur) {
      drawVideo(context, source, full(), width, height, "cover");
      return;
    }
    const pad = 36;
    if (blurCanvas.width !== width + 2 * pad) blurCanvas.width = width + 2 * pad;
    if (blurCanvas.height !== height + 2 * pad) blurCanvas.height = height + 2 * pad;
    const padded = blurCanvas.getContext("2d");
    padded.save();
    padded.translate(pad, pad);
    drawVideo(padded, source, full(), width, height, "cover");
    padded.restore();
    // Extend the edge pixels before blurring so the filter never samples transparent margins.
    padded.drawImage(blurCanvas, pad, pad, 1, height, 0, pad, pad, height);
    padded.drawImage(blurCanvas, pad + width - 1, pad, 1, height, pad + width, pad, pad, height);
    padded.drawImage(blurCanvas, 0, pad, blurCanvas.width, 1, 0, 0, blurCanvas.width, pad);
    padded.drawImage(blurCanvas, 0, pad + height - 1, blurCanvas.width, 1, 0, pad + height, blurCanvas.width, pad);
    context.save();
    context.filter = "blur(12px)";
    context.drawImage(blurCanvas, -pad, -pad);
    context.restore();
  }

  function drawOutput() {
    const ratio = Math.min(1, 900 / Math.max(draft.width, draft.height));
    const width = Math.max(1, Math.round(draft.width * ratio));
    const height = Math.max(1, Math.round(draft.height * ratio));
    if (outputCanvas.width !== width) outputCanvas.width = width;
    if (outputCanvas.height !== height) outputCanvas.height = height;
    const context = outputCanvas.getContext("2d");
    context.fillStyle = "#080b10";
    context.fillRect(0, 0, outputCanvas.width, outputCanvas.height);
    const main = draft.layers.find(layer => layer.role === "main");
    if (frame && main && draft.background !== "black")
      drawBackground(context, main.source, outputCanvas.width, outputCanvas.height, draft.background === "main_blur");
    for (const layer of draft.layers) {
      if (layer.role === "background" || layer.enabled === false) continue;
      context.save();
      context.globalAlpha = layer.opacity;
      drawVideo(context, layer.source, layer.destination, outputCanvas.width, outputCanvas.height, layer.fit, layer.anchor);
      context.restore();
    }
    const layer = draft.layers[layerIndex];
    if (layer.enabled !== false) outline(context, layer.destination, outputCanvas.width, outputCanvas.height, !layer.locked);
  }

  function schedulePreview() {
    if (previewFrame) return;
    previewFrame = requestAnimationFrame(() => {
      previewFrame = 0;
      drawSource();
      drawOutput();
    });
  }

  function updateHistoryButtons() {
    element("layoutUndo").disabled = busy || !undo.length;
    element("layoutRedo").disabled = busy || !redo.length;
  }

  function checkpoint() {
    undo.push({ draft: structuredClone(draft), layerIndex });
    if (undo.length > 50) undo.shift();
    redo.length = 0;
    updateHistoryButtons();
  }

  function restoreEdit(from, to) {
    if (busy || !from.length) return;
    to.push({ draft: structuredClone(draft), layerIndex });
    ({ draft, layerIndex } = from.pop());
    renderFields();
    changed();
  }
  element("layoutUndo").addEventListener("click", () => restoreEdit(undo, redo));
  element("layoutRedo").addEventListener("click", () => restoreEdit(redo, undo));

  function changed() {
    dirty = true;
    schedulePreview();
  }

  function bind(id, apply) {
    element(id).addEventListener("change", event => {
      if (busy) return;
      checkpoint();
      apply(event.target.value);
      changed();
    });
  }
  bind("layoutName", value => { draft.name = value; });
  bind("layoutWidth", value => resizeCanvas("width", value));
  bind("layoutHeight", value => resizeCanvas("height", value));
  function resizeCanvas(axis, value) {
    draft[axis] = Math.max(16, Math.min(8192, Math.round(Number(value) || draft[axis])));
    draft.layers.forEach(layer => updateDestinationFromSource(layer));
    renderFields();
  }
  bind("layoutBackground", value => { draft.background = value; });
  function clampCropPosition(value, size) {
    return Math.max(0, Math.min(1 - size, value));
  }

  function setSourceSize(axis, value) {
    const layer = draft.layers[layerIndex];
    const entered = Number(value);
    if (!Number.isFinite(entered) || entered < 1) return renderFields();
    const size = sourceSize();
    const old = layer.source;
    let width = axis === "width" ? entered / size.width : old.width;
    let height = axis === "height" ? entered / size.height : old.height;
    if (layer.sourceAspect && layer.sourceAspect !== "free") {
      const [a, b] = layer.sourceAspect.split(":").map(Number);
      const ratio = a * size.height / (b * size.width);
      if (axis === "width") height = width / ratio;
      else width = height * ratio;
      const fit = Math.min(1, 1 / width, 1 / height);
      width *= fit;
      height *= fit;
    }
    width = Math.min(1, width);
    height = Math.min(1, height);
    layer.source = { x: clampCropPosition(old.x + (old.width - width) / 2, width),
      y: clampCropPosition(old.y + (old.height - height) / 2, height), width, height };
    updateDestinationFromSource(layer);
    renderFields();
  }
  bind("layoutSourceWidth", value => setSourceSize("width", value));
  bind("layoutSourceHeight", value => setSourceSize("height", value));

  function setSourceCenter(axis, value) {
    const layer = draft.layers[layerIndex];
    const entered = Number(value);
    if (value !== "" && Number.isFinite(entered)) {
      const dimension = axis === "x" ? "width" : "height";
      const extent = layer.source[dimension];
      layer.source[axis] = clampCropPosition(entered / sourceSize()[dimension] - extent / 2, extent);
    }
    renderFields(false);
  }
  bind("layoutSourceCenterX", value => setSourceCenter("x", value));
  bind("layoutSourceCenterY", value => setSourceCenter("y", value));
  element("layoutDrawCrop").onclick = () => {
    if (busy || draft.layers[layerIndex].locked) return;
    drawSourceCrop = !drawSourceCrop;
    element("layoutDrawCrop").setAttribute("aria-pressed", String(drawSourceCrop));
  };
  bind("layoutFit", value => {
    const layer = draft.layers[layerIndex];
    const width = layer.destination.width * draft.width;
    layer.fit = value;
    updateDestinationFromSource(layer, value === "stretch" ? 100 : width / sizeBasis(layer).width * 100);
    renderSizeFields();
  });
  bind("layoutOpacity", value => { draft.layers[layerIndex].opacity = Number(value); });
  function setLayerSize(value, axis) {
    const layer = draft.layers[layerIndex];
    const entered = Number(value);
    if (Number.isFinite(entered) && entered > 0) {
      const percent = axis ? entered * 100 / sizeBasis(layer)[axis] : entered;
      updateDestinationFromSource(layer, percent);
    }
    renderSizeFields();
  }
  bind("layoutScale", value => setLayerSize(value));
  bind("layoutLayerWidth", value => setLayerSize(value, "width"));
  bind("layoutLayerHeight", value => setLayerSize(value, "height"));
  element("layoutFitWidth").addEventListener("click", () => {
    if (busy) return;
    checkpoint();
    setLayerSize(draft.width, "width");
    changed();
  });

  for (const [id, portrait] of [["layoutPortrait", true], ["layoutLandscape", false]]) {
    element(id).addEventListener("click", () => {
      if (busy || draft.width === draft.height || (draft.height > draft.width) === portrait) return;
      checkpoint();
      [draft.width, draft.height] = [draft.height, draft.width];
      draft.layers.forEach(layer => updateDestinationFromSource(layer));
      renderFields();
      changed();
    });
  }
  for (const button of document.querySelectorAll("[data-layout-aspect]")) {
    button.addEventListener("click", () => {
      const layer = draft.layers[layerIndex];
      const aspect = button.dataset.layoutAspect;
      if (busy) return;
      checkpoint();
      setSourceAspect(layer, layer.sourceAspect === aspect ? "free" : aspect);
      renderFields();
      changed();
    });
  }
  for (const [id, align] of [["layoutAlignLeft", 0], ["layoutAlignCenter", 0.5], ["layoutAlignRight", 1]]) {
    element(id).addEventListener("click", () => {
      const layer = draft.layers[layerIndex];
      if (busy) return;
      checkpoint();
      layer.destination.x = align === 0 ? 0 : align === 1 ? 1 - layer.destination.width : (1 - layer.destination.width) / 2;
      changed();
    });
  }
  for (const [id, align] of [["layoutSourceLeft", 0], ["layoutSourceCenter", 0.5], ["layoutSourceRight", 1]]) {
    element(id).addEventListener("click", () => {
      const layer = draft.layers[layerIndex];
      if (busy || layer.locked) return;
      checkpoint();
      layer.source.x = (1 - layer.source.width) * align;
      renderFields(false);
      changed();
    });
  }
  element("layoutSnap").addEventListener("change", () => {
    status.textContent = element("layoutSnap").checked ? "Snapping enabled." : "Snapping disabled.";
  });

  function updateFrameFromPlayer() {
    if (!player.videoWidth || !player.videoHeight) return;
    const canvas = document.createElement("canvas");
    canvas.width = player.videoWidth;
    canvas.height = player.videoHeight;
    canvas.getContext("2d").drawImage(player, 0, 0);
    frame = canvas;
    sourceCanvas.height = Math.round(sourceCanvas.width * frame.height / frame.width);
    const time = element("layoutFrameTime");
    if (time) time.value = `${Math.floor(player.currentTime / 60).toString().padStart(2, "0")}:${Math.floor(player.currentTime % 60).toString().padStart(2, "0")}`;
    schedulePreview();
  }

  function discardEdits() {
    return !dirty || window.confirm("Discard changes to this layout?");
  }

  async function activateLayoutWorkspace() {
    if (editorActive) return;
    editorActive = true;
    busy = true;
    presetList.disabled = true;
    player.pause();
    frame = null;
    if (player.readyState >= 2 && player.videoWidth && player.videoHeight)
      updateFrameFromPlayer();
    const seek = element("layoutFrameSeek");
    seek.max = String(Math.max(0, Number(player.duration || 0)));
    seek.value = String(Number(player.currentTime || 0));
    seek.oninput = () => { player.currentTime = Number(seek.value); };
    player.addEventListener("seeked", updateFrameFromPlayer);
    dialog.hidden = false;
    try {
      if (!dirty) await loadPresets(selected?.id);
      else {
        renderFields();
        schedulePreview();
      }
    } catch (error) {
      status.textContent = error.message;
    } finally {
      busy = false;
      presetList.disabled = false;
      renderFields();
    }
  }

  function deactivateLayoutWorkspace() {
    if (!editorActive) return;
    editorActive = false;
    dialog.hidden = true;
    const seek = element("layoutFrameSeek");
    seek.oninput = null;
    player.removeEventListener("seeked", updateFrameFromPlayer);
    frame = null;
    if (previewFrame) cancelAnimationFrame(previewFrame);
    previewFrame = 0;
  }

  window.activateLayoutWorkspace = activateLayoutWorkspace;
  window.deactivateLayoutWorkspace = deactivateLayoutWorkspace;
  if (document.getElementById("app").classList.contains("layout-mode"))
    activateLayoutWorkspace();

  element("layoutClose").addEventListener("click", () => {
    if (!busy && discardEdits()) window.leaveLayoutWorkspace?.();
  });
  presetList.addEventListener("change", () => {
    if (busy || !discardEdits()) {
      presetList.value = selected?.id || "";
      return;
    }
    choose(presets.find(record => record.id === presetList.value));
  });
  element("layoutNew").addEventListener("click", () => {
    if (busy || !discardEdits()) return;
    presetList.value = "";
    choose(null);
  });
  element("layoutSave").addEventListener("click", async () => {
    if (busy) return;
    busy = true;
    renderFields();
    try {
      const record = selected
        ? await request("/api/layouts/" + selected.id, "PUT", { revision: selected.revision, preset: draft })
        : await request("/api/layouts", "POST", draft);
      await loadPresets(record.id);
      status.textContent = "Layout saved.";
    } catch (error) { status.textContent = error.message; }
    finally { busy = false; renderFields(); }
  });
  element("layoutArchive").addEventListener("click", async () => {
    if (!selected || busy || !discardEdits()) return;
    busy = true;
    renderFields();
    try {
      await request("/api/layouts/" + selected.id + "/archive?revision=" + selected.revision, "POST");
      await loadPresets();
    } catch (error) { status.textContent = error.message; }
    finally { busy = false; renderFields(); }
  });
  function updateLayerSelection() {
    for (const row of layerList.children) {
      const active = Number(row.dataset.index) === layerIndex;
      row.classList.toggle("is-selected", active);
      row.querySelector(".layout-layer-name")?.setAttribute("aria-pressed", String(active));
    }
  }

  function selectLayer(index) {
    if (busy) return;
    drawSourceCrop = false;
    layerIndex = index;
    renderFields(false);
    schedulePreview();
  }

  function moveLayer(from, to) {
    if (busy || draft.layers[from]?.locked || from === to || to < 0 || to >= draft.layers.length) return;
    const active = draft.layers[layerIndex];
    checkpoint();
    const [layer] = draft.layers.splice(from, 1);
    draft.layers.splice(to, 0, layer);
    layerIndex = draft.layers.indexOf(active);
    renderFields();
    changed();
  }

  function layerButton(label, title, action, disabled = false) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    button.title = title;
    button.setAttribute("aria-label", title);
    button.disabled = busy || disabled;
    button.onclick = action;
    return button;
  }

  function renameLayer(layer, button) {
    if (busy || layer.locked) return;
    const input = document.createElement("input");
    input.value = layer.name;
    input.maxLength = 80;
    input.setAttribute("aria-label", "Layer name");
    let done = false;
    function finish(save) {
      if (done) return;
      done = true;
      const name = input.value.trim();
      if (save && name && name !== layer.name) {
        checkpoint();
        layer.name = name;
        changed();
      }
      renderFields();
    }
    input.onblur = () => finish(true);
    input.onkeydown = event => {
      if (!["Enter", "Escape"].includes(event.key)) return;
      event.preventDefault();
      event.stopPropagation();
      finish(event.key === "Enter");
    };
    button.replaceWith(input);
    input.focus();
    input.select();
  }

  function renderLayerStack() {
    layerList.replaceChildren();
    for (let index = draft.layers.length - 1; index >= 0; index--) {
      const layer = draft.layers[index];
      const row = document.createElement("li");
      row.dataset.index = index;
      row.className = "layout-layer-row";
      row.classList.toggle("is-hidden", layer.enabled === false);
      row.draggable = !busy && !layer.locked;
      const name = layerButton(layer.name, layer.name, () => selectLayer(index));
      name.title = layer.name + " · double-click or F2 to rename";
      name.className = "layout-layer-name";
      name.ondblclick = () => renameLayer(layer, name);
      name.onkeydown = event => {
        if (event.key !== "F2") return;
        event.preventDefault();
        renameLayer(layer, name);
      };
      const eye = layerButton(layer.enabled === false ? "⊘" : "👁",
        layer.enabled === false ? "Show layer" : "Hide layer", () => {
          checkpoint();
          layer.enabled = layer.enabled === false;
          renderFields();
          changed();
        });
      const lock = layerButton(layer.locked ? "🔒" : "🔓",
        layer.locked ? "Unlock layer" : "Lock layer", () => {
          checkpoint();
          layer.locked = !layer.locked;
          renderFields();
          changed();
        });
      const trash = layerButton("🗑", layer.role === "main" ? "The MAIN layer is required" : "Delete layer",
        () => {
          const active = draft.layers[layerIndex];
          checkpoint();
          draft.layers.splice(index, 1);
          layerIndex = active === layer ? Math.min(index, draft.layers.length - 1) : draft.layers.indexOf(active);
          renderFields();
          changed();
        }, layer.role === "main" || layer.locked);
      for (const icon of [eye, lock, trash]) icon.className = "layout-layer-icon";
      row.append(name, eye, lock, trash);
      row.ondragstart = event => {
        event.dataTransfer.setData("application/x-precut-layer", layer.id);
        event.dataTransfer.effectAllowed = "move";
      };
      function above(event) {
        const bounds = row.getBoundingClientRect();
        return event.clientY < bounds.top + bounds.height / 2;
      }
      row.ondragover = event => {
        if (!event.dataTransfer.types.includes("application/x-precut-layer")) return;
        event.preventDefault();
        row.classList.toggle("drop-above", above(event));
        row.classList.toggle("drop-below", !above(event));
      };
      row.ondragleave = event => {
        if (!row.contains(event.relatedTarget)) row.classList.remove("drop-above", "drop-below");
      };
      row.ondrop = event => {
        row.classList.remove("drop-above", "drop-below");
        const from = draft.layers.findIndex(item => item.id === event.dataTransfer.getData("application/x-precut-layer"));
        if (from < 0 || from === index) return;
        event.preventDefault();
        const insertion = index + (above(event) ? 1 : 0);
        moveLayer(from, insertion - (from < insertion ? 1 : 0));
      };
      layerList.append(row);
    }
    updateLayerSelection();
  }
  element("layoutAdd").addEventListener("click", () => {
    if (busy || draft.layers.length >= 12) return;
    checkpoint();
    const layer = makeLayer("overlay", "Overlay");
    layer.source = { x: 0, y: 0, width: 0.4, height: 0.2 };
    layer.destination = { ...layer.source, x: 0.05, y: 0.05 };
    updateDestinationFromSource(layer, 100, false);
    draft.layers.push(layer);
    layerIndex = draft.layers.length - 1;
    renderFields();
    changed();
  });
  for (const [id, delta] of [["layoutBack", -1], ["layoutFront", 1]]) {
    element(id).addEventListener("click", () => moveLayer(layerIndex, layerIndex + delta));
  }

  function snapPosition(rect, ignoreLayer) {
    if (!element("layoutSnap").checked) return rect;
    const threshold = 0.018;
    let x = rect.x, y = rect.y, bestX = threshold, bestY = threshold;
    const xPoints = [rect.x, rect.x + rect.width, rect.x + rect.width / 2];
    const yPoints = [rect.y, rect.y + rect.height, rect.y + rect.height / 2];
    for (const other of draft.layers) {
      if (other === ignoreLayer || other.enabled === false) continue;
      const ox = [other.destination.x, other.destination.x + other.destination.width, other.destination.x + other.destination.width / 2];
      const oy = [other.destination.y, other.destination.y + other.destination.height, other.destination.y + other.destination.height / 2];
      for (let i = 0; i < xPoints.length; i++) for (const target of ox) {
        const distance = Math.abs(xPoints[i] - target);
        if (distance < bestX) { bestX = distance; x = rect.x + target - xPoints[i]; }
      }
      for (let i = 0; i < yPoints.length; i++) for (const target of oy) {
        const distance = Math.abs(yPoints[i] - target);
        if (distance < bestY) { bestY = distance; y = rect.y + target - yPoints[i]; }
      }
    }
    return { ...rect, x: keepPartVisible(x, rect.width), y: keepPartVisible(y, rect.height) };
  }

  function bindCanvas(canvas, key) {
    let drag;
    const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
    const point = (event, bounds) => ({
      x: (event.clientX - bounds.left) / bounds.width,
      y: (event.clientY - bounds.top) / bounds.height,
    });
    function imageBounds() {
      const box = canvas.getBoundingClientRect();
      const scale = Math.min(box.width / canvas.width, box.height / canvas.height);
      if (scale <= 0) return null;
      const width = canvas.width * scale, height = canvas.height * scale;
      return { width, height, left: box.left + (box.width - width) / 2,
        top: box.top + (box.height - height) / 2 };
    }

    canvas.addEventListener("pointerdown", event => {
      if (event.button !== 0 || busy) return;
      const bounds = imageBounds();
      if (!bounds) return;
      const start = point(event, bounds);
      if (start.x < 0 || start.x > 1 || start.y < 0 || start.y > 1) return;
      const layer = draft.layers[layerIndex];
      if (layer.locked) return;
      const rect = { ...layer[key] };
      const right = rect.x + rect.width, bottom = rect.y + rect.height;
      const inside = start.x >= rect.x && start.x <= right && start.y >= rect.y && start.y <= bottom;
      const forceDraw = key === "source" && drawSourceCrop;
      const resize = forceDraw ? null : resizeHandleAt(rect, start, bounds);
      const draw = key === "source" && (forceDraw || (!inside && !resize));
      if (!resize && !inside && !draw) return;
      drag = { start, bounds, layer, rect, resize, draw, id: event.pointerId };
      canvas.setPointerCapture(event.pointerId);
    });
    canvas.addEventListener("pointermove", event => {
      if (!drag) {
        const bounds = imageBounds();
        const rect = draft.layers[layerIndex][key];
        const cursor = bounds && resizeHandleAt(rect, point(event, bounds), bounds);
        canvas.style.cursor = cursor ? cursor[2] + "-resize" : key === "source" ? "crosshair" : "move";
        return;
      }
      if (drag.id !== event.pointerId) return;
      const { start, bounds, layer, rect, resize, draw } = drag;
      const now = point(event, bounds);
      if (!drag.checkpoint) { checkpoint(); drag.checkpoint = true; }
      const aspectValue = layer.sourceAspect || "free";
      const aspect = aspectValue === "free" ? 0 : aspectValue.split(":").map(Number).reduce((a, b) => a / b);
      const enforce = key === "source" && aspect > 0;
      if (draw) {
        const dx = clamp(now.x, 0, 1) - start.x;
        const dy = clamp(now.y, 0, 1) - start.y;
        let width = Math.max(0.001, Math.abs(dx));
        let height = Math.max(0.001, Math.abs(dy));
        if (enforce) {
          const size = sourceSize();
          const ratio = aspect * size.height / size.width;
          const maxWidth = dx < 0 ? start.x : 1 - start.x;
          const maxHeight = dy < 0 ? start.y : 1 - start.y;
          width = Math.min(maxWidth, maxHeight * ratio, Math.max(width, height * ratio));
          height = width / ratio;
          if (width < 0.001 || height < 0.001) return;
        }
        layer.source = {
          x: clamp(dx < 0 ? start.x - width : start.x, 0, 1 - width),
          y: clamp(dy < 0 ? start.y - height : start.y, 0, 1 - height),
          width, height,
        };
      } else if (resize) {
        const next = resizeFromHandle(rect, resize, now.x - start.x, now.y - start.y, bounds, key, layer);
        if (!next) return;
        layer[key] = next;
        if (key === "destination") {
          layer.destinationScale = Math.max(0.01, Math.min(400, getScale(layer)));
          layer.scaleBasis = "source_pixels";
        }
      } else {
        const moved = {
          ...rect,
          x: (key === "source" ? clampCropPosition : keepPartVisible)(rect.x + now.x - start.x, rect.width),
          y: (key === "source" ? clampCropPosition : keepPartVisible)(rect.y + now.y - start.y, rect.height),
        };
        layer[key] = key === "destination" ? snapPosition(moved, layer) : moved;
      }
      if (key === "source" && (draw || resize)) updateDestinationFromSource(layer);
      changed();
    });
    const finish = event => {
      if (!drag || drag.id !== event.pointerId) return;
      if (key === "source" && drag.draw) drawSourceCrop = false;
      drag = null;
      renderFields();
      schedulePreview();
    };
    canvas.addEventListener("pointerup", finish);
    canvas.addEventListener("pointercancel", finish);
    canvas.addEventListener("lostpointercapture", finish);
  }
  bindCanvas(sourceCanvas, "source");
  bindCanvas(outputCanvas, "destination");
})();

