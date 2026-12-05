(() => {
  const element = id => document.getElementById(id);
  const dialog = element("exportAssembly");
  const status = element("assemblyStatus");
  const presetBox = element("assemblyPreset");
  const itemsBox = element("assemblyItems");
  const fpsBox = element("assemblyFPS");
  const widthBox = element("assemblyWidth");
  const heightBox = element("assemblyHeight");
  const scaleBox = element("assemblyScale");
  const resetSize = element("assemblyResetSize");
  let originalSize = null;
  let sizeRequest = 0;
  const markersBox = element("assemblyMarkers");
  let projectId, draft, presets, marked, clips;
  let selectedClipId = null;
  let draggedClipId = null;
  let busy = false;
  let dirty = false;
  let checkedPlan = null;
  const exportButton = element("assemblyExport");
  const sampleVideo = document.createElement("video");
  sampleVideo.preload = "metadata";
  sampleVideo.muted = true;
  const previewPanel = element("assemblyPreview");
  const previewCanvas = element("assemblyPreviewCanvas");
  const previewTime = element("assemblyPreviewTime");
  const previewStatus = element("assemblyPreviewStatus");
  let previewRequest = 0, previewPlan = null;
  let sampleUrl = "";

  function syncSizeFields() {
    widthBox.placeholder = originalSize ? String(originalSize.width) : "Preset width";
    heightBox.placeholder = originalSize ? String(originalSize.height) : "Preset height";
    scaleBox.placeholder = originalSize ? "100" : "Choose a layout";
    scaleBox.value = originalSize && widthBox.value
      ? String(Number((100 * Number(widthBox.value) / originalSize.width).toFixed(2))) : "";
    for (const control of [widthBox, heightBox, scaleBox, resetSize])
      control.disabled = busy || !originalSize;
  }

  async function updateOriginalSize() {
    const sequence = ++sizeRequest;
    const first = draft?.items[0];
    const record = first
      ? presets.find(preset => preset.id === first.preset_id && preset.revision === first.preset_revision)
      : presets?.find(preset => preset.id === presetBox.value);
    originalSize = record?.preset || null;
    syncSizeFields();
    if (originalSize || !first) return;
    try {
      const revision = await request(`/api/layouts/${first.preset_id}/revisions/${first.preset_revision}`);
      if (sequence !== sizeRequest) return;
      originalSize = revision.preset;
      syncSizeFields();
    } catch (error) {
      if (sequence === sizeRequest) status.textContent = error.message;
    }
  }

  function applySize(field, entered) {
    if (!originalSize) return;
    if (!entered) {
      widthBox.value = "";
      heightBox.value = "";
    } else {
      const value = Number(entered);
      if (!Number.isFinite(value) || value <= 0) return syncSizeFields();
      const { width, height } = originalSize;
      let a = width, b = height;
      while (b) [a, b] = [b, a % b];
      const unitWidth = width / a, unitHeight = height / a;
      const scale = field === "scale" ? value / 100 : value / originalSize[field];
      const minimum = Math.ceil(16 / Math.min(unitWidth, unitHeight));
      const maximum = Math.floor(8192 / Math.max(unitWidth, unitHeight));
      const steps = Math.max(minimum, Math.min(maximum, Math.round(a * scale)));
      widthBox.value = String(steps * unitWidth);
      heightBox.value = String(steps * unitHeight);
    }
    dirty = true;
    syncSizeFields();
    syncExportButton();
    if (selectedClipId) loadPreview();
  }

  function clearPreview() {
    previewRequest++;
    previewPlan = null;
    previewPanel.hidden = true;
    sampleVideo.pause();
    sampleVideo.removeAttribute("src");
    sampleVideo.load();
    sampleUrl = "";
  }

  function drawPreview() {
    if (!previewPlan || sampleVideo.readyState < 2) return;
    const { plan, scale } = previewPlan;
    const ctx = previewCanvas.getContext("2d");
    ctx.fillStyle = "#000";
    ctx.fillRect(0, 0, previewCanvas.width, previewCanvas.height);
    function draw(mapping, opacity = 1, blur = false) {
      const s = mapping.source, d = mapping.destination;
      ctx.save();
      ctx.globalAlpha = opacity;
      if (blur) ctx.filter = "blur(10px)";
      ctx.drawImage(sampleVideo, s.x, s.y, s.width, s.height,
        d.x * scale, d.y * scale, d.width * scale, d.height * scale);
      ctx.restore();
    }
    const item = plan.items[0];
    if (item.background) draw(item.background, 1, item.background_mode === "main_blur");
    for (const layer of item.layers) draw(layer, layer.opacity);
    previewStatus.textContent = "";
  }

  async function loadPreview() {
    const clip = selectedClip();
    const item = draft?.items.find(entry => entry.clip_id === selectedClipId);
    if (!clip || !item || !clip.video_id) { clearPreview(); return; }
    const ticket = ++previewRequest;
    previewPlan = null;
    previewPanel.hidden = false;
    previewTime.disabled = true;
    previewStatus.textContent = "Loading composed preview…";
    try {
      const settings = { ...payload(), items: [item], markers: false };
      const plan = await request(endpoint() + "/preflight", "POST", settings);
      if (ticket !== previewRequest) return;
      if (plan.items[0].missing) throw new Error("Source media is missing.");
      const scale = Math.min(1, 960 / Math.max(plan.width, plan.height));
      previewPlan = { plan, scale };
      previewCanvas.width = Math.max(1, Math.round(plan.width * scale));
      previewCanvas.height = Math.max(1, Math.round(plan.height * scale));
      previewTime.min = String(clip.start);
      previewTime.max = String(clip.end);
      previewTime.value = String(clip.start);
      const url = "/media/video/" + clip.video_id;
      if (url !== sampleUrl) {
        sampleUrl = url;
        sampleVideo.src = url;
      } else if (sampleVideo.readyState >= 1) {
        seekSample();
      }
    } catch (error) {
      if (ticket === previewRequest) previewStatus.textContent = error.message;
    }
  }

  function seekSample() {
    if (!previewPlan || sampleVideo.readyState < 1) return;
    previewTime.disabled = false;
    sampleVideo.currentTime = Number(previewTime.value);
    drawPreview();
  }
  sampleVideo.addEventListener("loadedmetadata", seekSample);
  sampleVideo.addEventListener("loadeddata", drawPreview);
  sampleVideo.addEventListener("seeked", drawPreview);
  sampleVideo.addEventListener("error", () => {
    if (!previewPanel.hidden && previewPlan) previewStatus.textContent = "Could not decode the sample frame.";
  });
  previewTime.addEventListener("input", seekSample);
  function syncExportButton() {
    exportButton.disabled = busy || !draft || !checkedPlan || checkedPlan.payload !== JSON.stringify(payload());
  }
  const endpoint = () => `/api/projects/${projectId}/assembly`;

  async function request(url, method = "GET", data) {
    const response = await fetch(url, {
      method,
      ...(data ? { headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) } : {}),
    });
    const result = await response.json();
    if (!response.ok) {
      const detail = Array.isArray(result.detail) ? result.detail.map(item => item.msg).join(" ") : result.detail;
      throw new Error(detail || "Assembly request failed.");
    }
    return result;
  }

  function button(label, disabled, action) {
    const control = document.createElement("button");
    control.type = "button";
    control.textContent = label;
    control.disabled = disabled || busy;
    control.addEventListener("click", action);
    return control;
  }

  function selectedClip() {
    return draft?.items.some(item => item.clip_id === selectedClipId) ? clips.get(selectedClipId) : null;
  }

  function renderTrim() {
    const clip = selectedClip();
    const inspector = element("assemblyTrim");
    inspector.hidden = !clip;
    inspector.disabled = busy;
    if (clip) {
      element("assemblyClipTitle").textContent = clip.category;
      element("assemblyClipIn").value = clip.start;
      element("assemblyClipOut").value = clip.end;
    }
  }

  function moveClip(from, to) {
    if (busy || from < 0 || to < 0 || to >= draft.items.length || from === to) return;
    const [item] = draft.items.splice(from, 1);
    draft.items.splice(to, 0, item);
    dirty = true;
    render();
    updateOriginalSize();
  }

  function render() {
    itemsBox.replaceChildren();
    syncExportButton();
    renderTrim();
    if (!draft) return;
    element("assemblyAdd").disabled = busy || !marked.length || !presetBox.value;
    element("assemblySave").disabled = busy;
    element("assemblyPreflight").disabled = busy || !draft.items.length;
    markersBox.disabled = busy;
    fpsBox.disabled = busy;
    syncSizeFields();
    draft.items.forEach((clip, index) => {
      const row = document.createElement("li");
      const controls = document.createElement("div");
      const handle = document.createElement("span");
      handle.className = "assembly-drag-handle";
      handle.title = "Drag to reorder";
      handle.setAttribute("aria-hidden", "true");
      handle.textContent = "⠿";
      handle.draggable = !busy;
      handle.addEventListener("dragstart", event => {
        draggedClipId = clip.clip_id;
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("text/plain", String(clip.clip_id));
      });
      handle.addEventListener("dragend", () => { draggedClipId = null; });
      row.addEventListener("dragover", event => {
        if (draggedClipId === null || draggedClipId === clip.clip_id || busy) return;
        event.preventDefault();
        event.dataTransfer.dropEffect = "move";
        row.classList.add("assembly-drop-target");
      });
      row.addEventListener("dragleave", event => {
        if (!row.contains(event.relatedTarget)) row.classList.remove("assembly-drop-target");
      });
      row.addEventListener("drop", event => {
        if (draggedClipId === null || busy) return;
        event.preventDefault();
        const from = draft.items.findIndex(item => item.clip_id === draggedClipId);
        draggedClipId = null;
        row.classList.remove("assembly-drop-target");
        moveClip(from, index);
      });
      const title = button(clips.get(clip.clip_id)?.category || `Clip ${clip.clip_id}`, false, () => {
        selectedClipId = clip.clip_id;
        renderTrim();
        loadPreview();
      });
      const layout = document.createElement("select");
      const selection = `${clip.preset_id}:${clip.preset_revision}`;
      layout.setAttribute("aria-label", `Layout for ${title.textContent}`);
      layout.disabled = busy;
      presets.forEach(preset => layout.add(new Option(preset.preset.name, `${preset.id}:${preset.revision}`)));
      if (![...layout.options].some(option => option.value === selection)) {
        const preset = presets.find(record => record.id === clip.preset_id);
        layout.add(new Option(`${preset?.preset.name || "Saved layout"} · revision ${clip.preset_revision}`, selection));
      }
      layout.value = selection;
      layout.addEventListener("change", () => {
        const [id, revision] = layout.value.split(":");
        clip.preset_id = id;
        clip.preset_revision = Number(revision);
        updateOriginalSize();
        dirty = true;
        syncExportButton();
        if (clip.clip_id === selectedClipId) loadPreview();
      });
      const retimeLabel = document.createElement("label");
      retimeLabel.className = "assembly-check";
      const retime = document.createElement("input");
      retime.type = "checkbox";
      retime.checked = clip.preserve_frames;
      retime.disabled = busy;
      retime.addEventListener("change", () => { clip.preserve_frames = retime.checked; dirty = true; syncExportButton(); });
      retimeLabel.append(retime, "Preserve frames");
      function move(offset) {
        moveClip(index, index + offset);
      }
      controls.append(handle, title, layout, retimeLabel,
        button("Up", index === 0, () => move(-1)),
        button("Down", index === draft.items.length - 1, () => move(1)),
        button("Remove", false, () => {
          draft.items.splice(index, 1);
          updateOriginalSize();
          if (selectedClipId === clip.clip_id) { selectedClipId = null; clearPreview(); }
          dirty = true;
          render();
        }));
      row.append(controls);
      itemsBox.append(row);
    });
  }

  element("showAssembly").addEventListener("click", async () => {
    if (!activeProjectId || busy || !dialog.hidden) return;
    player.pause();
    projectId = activeProjectId;
    draft = null;
    checkedPlan = null;
    syncExportButton();
    marked = [...exportSelection];
    clips = new Map(projectItems().map(clip => [clip.id, clip]));
    selectedClipId = null;
    status.textContent = "Loading assembly…";
    [element("assemblyAdd"), element("assemblySave"), element("assemblyPreflight")].forEach(control => { control.disabled = true; });
    busy = true;
    dialog.hidden = false;
    try {
      [draft, presets] = await Promise.all([request(endpoint()), request("/api/layouts")]);
      presetBox.replaceChildren(...presets.map(preset => new Option(preset.preset.name, preset.id)));
      fpsBox.value = draft.fps || "";
      originalSize = null;
      widthBox.value = draft.output_width ?? "";
      heightBox.value = draft.output_height ?? "";
      markersBox.checked = draft.markers;
      dirty = false;
      status.textContent = presets.length ? "" : "Create a layout preset before adding clips.";
    } catch (error) {
      status.textContent = error.message;
    } finally { busy = false; render(); if (draft) updateOriginalSize(); }
  });
  const mayClose = () => !busy && (!dirty || window.confirm("Discard changes to this assembly?"));
  function closeAssembly() { if (mayClose()) { clearPreview(); dialog.hidden = true; } }
  element("assemblyClose").addEventListener("click", closeAssembly);
  dialog.addEventListener("keydown", event => {
    if (event.key === "Escape") closeAssembly();
  });
  element("assemblyAdd").addEventListener("click", () => {
    const preset = presets.find(item => item.id === presetBox.value);
    if (!preset || busy) return;
    const included = new Set(draft.items.map(item => item.clip_id));
    const newItems = marked.filter(id => !included.has(id));
    newItems.forEach(id => draft.items.push({
      clip_id: id, preset_id: preset.id, preset_revision: preset.revision, preserve_frames: false,
    }));
    dirty ||= newItems.length > 0;
    render();
    updateOriginalSize();
  });
  for (const control of [fpsBox, markersBox]) control.addEventListener("input", () => { dirty = true; syncExportButton(); });
  for (const [control, field] of [[widthBox, "width"], [heightBox, "height"], [scaleBox, "scale"]])
    control.addEventListener("change", () => applySize(field, control.value));
  resetSize.addEventListener("click", () => applySize("scale", ""));
  presetBox.addEventListener("change", updateOriginalSize);

  function payload() {
    return { ...draft, fps: fpsBox.value.trim() || null, markers: markersBox.checked,
      output_width: widthBox.value ? Number(widthBox.value) : null,
      output_height: heightBox.value ? Number(heightBox.value) : null };
  }
  element("assemblySave").addEventListener("click", async () => {
    if (busy) return;
    busy = true;
    render();
    try {
      draft = await request(endpoint(), "PUT", payload());
      dirty = false;
      status.textContent = "Assembly draft saved.";
    } catch (error) { status.textContent = error.message; }
    finally { busy = false; render(); }
  });
  element("assemblyPreflight").addEventListener("click", async () => {
    if (busy) return;
    busy = true;
    render();
    try {
      checkedPlan = null;
      const checkedPayload = payload();
      const plan = await request(endpoint() + "/preflight", "POST", checkedPayload);
      if (plan.plan_id) checkedPlan = { id: plan.plan_id, payload: JSON.stringify(checkedPayload) };
      const missing = plan.items.filter(item => item.missing).length;
      status.textContent = `${plan.items.length} clips · ${plan.width} × ${plan.height} · ${plan.fps} fps · ${plan.end_frame} frames` +
        (missing ? ` · ${missing} missing source(s)` : "");
    } catch (error) { status.textContent = error.message; }
    finally { busy = false; render(); }
  });
  element("assemblySaveTrim").addEventListener("click", async () => {
    const clip = selectedClip();
    const start = element("assemblyClipIn").valueAsNumber;
    const end = element("assemblyClipOut").valueAsNumber;
    if (!clip || busy) return;
    if (!Number.isFinite(start) || !Number.isFinite(end) || start < 0 || end <= start) {
      status.textContent = "Enter a valid source time range.";
      return;
    }
    busy = true;
    checkedPlan = null;
    render();
    try {
      const updated = await request(endpoint() + "/clips/" + clip.id + "/trim", "PATCH", {
        start, end, expected_start: clip.start, expected_end: clip.end,
      });
      clips.set(clip.id, { ...clip, ...updated });
      await loadData();
      status.textContent = "Clip range saved in Review.";
      loadPreview();
    } catch (error) {
      status.textContent = error.message;
    } finally { busy = false; render(); }
  });

  exportButton.addEventListener("click", async () => {
    syncExportButton();
    if (exportButton.disabled) return;
    busy = true;
    const planId = checkedPlan.id;
    checkedPlan = null;
    render();
    status.textContent = "Creating VEGAS project…";
    try {
      const result = await request(endpoint() + "/export", "POST", { draft: payload(), plan_id: planId });
      status.textContent = "Saved VEGAS project: " + result.veg_path;
      await loadData();
    } catch (error) {
      status.textContent = error.message;
    } finally { busy = false; render(); }
  });
})();
