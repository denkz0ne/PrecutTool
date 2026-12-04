(() => {
  const element = id => document.getElementById(id);
  const dialog = element("layoutEditor");
  const sourceCanvas = element("layoutSource");
  const outputCanvas = element("layoutOutput");
  const presetList = element("layoutPresetList");
  const layerList = element("layoutLayerList");
  const status = element("layoutStatus");
  const full = () => ({ x: 0, y: 0, width: 1, height: 1 });
  const makeLayer = (role, name) => ({
    id: crypto.randomUUID(), role, name, fit: "contain", opacity: 1,
    source: full(), destination: full(),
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
  let previewTimer;
  let previewRequest;
  let dirty = false;
  let busy = false;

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

  function choose(record) {
    selected = record || null;
    draft = record ? structuredClone(record.preset) : makePreset();
    layerIndex = 0;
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

  function renderFields() {
    const layer = draft.layers[layerIndex];
    element("layoutName").value = draft.name;
    element("layoutWidth").value = draft.width;
    element("layoutHeight").value = draft.height;
    element("layoutBackground").value = draft.background;
    element("layoutLayerName").value = layer.name;
    element("layoutFit").value = layer.fit;
    element("layoutOpacity").value = layer.opacity;
    layerList.replaceChildren(...draft.layers.map((item, index) => new Option(item.name, index)));
    layerList.value = layerIndex;
    element("layoutArchive").disabled = busy || !selected;
    element("layoutSave").disabled = busy;
    element("layoutRemove").disabled = layer.role === "main";
    element("layoutAdd").disabled = draft.layers.length >= 12;
    element("layoutBack").disabled = layerIndex === 0;
    element("layoutFront").disabled = layerIndex === draft.layers.length - 1;
    const fields = element("layoutBounds");
    fields.replaceChildren();
    for (const [key, title] of [["source", "Source %"], ["destination", "Output %"]]) {
      const group = document.createElement("fieldset");
      const legend = document.createElement("legend");
      legend.textContent = title;
      group.append(legend);
      for (const field of ["x", "y", "width", "height"]) {
        const label = document.createElement("label");
        label.textContent = field;
        const input = document.createElement("input");
        input.type = "number";
        input.min = "0";
        input.max = "100";
        input.step = "0.1";
        input.value = Number((layer[key][field] * 100).toFixed(2));
        input.addEventListener("change", () => {
          layer[key][field] = Number(input.value) / 100;
          changed();
        });
        label.append(input);
        group.append(label);
      }
      fields.append(group);
    }
  }

  function drawVideo(context, mapping, xScale, yScale) {
    if (!frame) return;
    const { source, destination } = mapping;
    context.drawImage(frame, source.x, source.y, source.width, source.height,
      destination.x * xScale, destination.y * yScale, destination.width * xScale, destination.height * yScale);
  }

  function outline(context, rect, w, h) {
    const x = rect.x * w, y = rect.y * h;
    const width = rect.width * w, height = rect.height * h;
    context.strokeStyle = "#5bc8ff";
    context.lineWidth = 2;
    context.strokeRect(x, y, width, height);
    context.fillStyle = "#5bc8ff";
    context.fillRect(x + width - 7, y + height - 7, 7, 7);
  }

  function drawSource() {
    const context = sourceCanvas.getContext("2d");
    context.clearRect(0, 0, sourceCanvas.width, sourceCanvas.height);
    if (frame) context.drawImage(frame, 0, 0, sourceCanvas.width, sourceCanvas.height);
    outline(context, draft.layers[layerIndex].source, sourceCanvas.width, sourceCanvas.height);
  }

  async function updatePreview() {
    previewRequest?.abort();
    const controller = new AbortController();
    previewRequest = controller;
    try {
      const mapped = await request("/api/layouts/preview", "POST", {
        source_width: frame?.width || 1920, source_height: frame?.height || 1080, preset: draft,
      }, controller.signal);
      if (controller.signal.aborted) return;
      const ratio = Math.min(1, 560 / Math.max(mapped.width, mapped.height));
      outputCanvas.width = Math.max(1, Math.round(mapped.width * ratio));
      outputCanvas.height = Math.max(1, Math.round(mapped.height * ratio));
      const context = outputCanvas.getContext("2d");
      const sx = outputCanvas.width / mapped.width, sy = outputCanvas.height / mapped.height;
      if (mapped.background) {
        context.filter = mapped.background_mode === "main_blur" ? "blur(10px)" : "none";
        drawVideo(context, mapped.background, sx, sy);
        context.filter = "none";
      }
      mapped.layers.forEach(layer => {
        context.globalAlpha = layer.opacity;
        drawVideo(context, layer, sx, sy);
      });
      context.globalAlpha = 1;
      outline(context, draft.layers[layerIndex].destination, outputCanvas.width, outputCanvas.height);
      status.textContent = frame ? "" : "Open a source video in Review to use its current frame.";
    } catch (error) {
      if (error.name !== "AbortError") status.textContent = error.message;
    }
  }

  function schedulePreview() {
    drawSource();
    previewRequest?.abort();
    clearTimeout(previewTimer);
    previewTimer = setTimeout(updatePreview, 70);
  }

  function changed() {
    dirty = true;
    schedulePreview();
  }

  function bind(id, apply) {
    element(id).addEventListener("change", event => {
      apply(event.target.value);
      changed();
    });
  }
  bind("layoutName", value => { draft.name = value; });
  bind("layoutWidth", value => { draft.width = Number(value); });
  bind("layoutHeight", value => { draft.height = Number(value); });
  bind("layoutBackground", value => { draft.background = value; });
  bind("layoutLayerName", value => {
    draft.layers[layerIndex].name = value;
    layerList.options[layerIndex].textContent = value;
  });
  bind("layoutFit", value => { draft.layers[layerIndex].fit = value; });
  bind("layoutOpacity", value => { draft.layers[layerIndex].opacity = Number(value); });

  function discardEdits() {
    return !dirty || window.confirm("Discard changes to this layout?");
  }

  element("showLayouts").addEventListener("click", async () => {
    player.pause();
    frame = null;
    if (player.readyState >= 2 && player.videoWidth && player.videoHeight) {
      frame = document.createElement("canvas");
      frame.width = player.videoWidth;
      frame.height = player.videoHeight;
      frame.getContext("2d").drawImage(player, 0, 0);
      sourceCanvas.height = Math.round(sourceCanvas.width * frame.height / frame.width);
    }
    dialog.showModal();
    try { await loadPresets(selected?.id); } catch (error) { status.textContent = error.message; }
  });
  element("layoutClose").addEventListener("click", () => {
    if (!busy && discardEdits()) dialog.close();
  });
  dialog.addEventListener("cancel", event => {
    if (busy || !discardEdits()) event.preventDefault();
  });
  dialog.addEventListener("close", () => {
    frame = null;
    clearTimeout(previewTimer);
    previewRequest?.abort();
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
        ? await request(`/api/layouts/${selected.id}`, "PUT", { revision: selected.revision, preset: draft })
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
      await request(`/api/layouts/${selected.id}/archive?revision=${selected.revision}`, "POST");
      await loadPresets();
    } catch (error) { status.textContent = error.message; }
    finally { busy = false; renderFields(); }
  });
  layerList.addEventListener("change", () => {
    layerIndex = Number(layerList.value);
    renderFields();
    schedulePreview();
  });
  element("layoutAdd").addEventListener("click", () => {
    if (draft.layers.length >= 12) return;
    const layer = makeLayer("overlay", "Overlay");
    layer.source = { x: 0, y: 0, width: 0.4, height: 0.2 };
    layer.destination = { x: 0.05, y: 0.05, width: 0.4, height: 0.2 };
    draft.layers.push(layer);
    layerIndex = draft.layers.length - 1;
    renderFields();
    changed();
  });
  element("layoutRemove").addEventListener("click", () => {
    if (draft.layers[layerIndex].role === "main") return;
    draft.layers.splice(layerIndex, 1);
    layerIndex = Math.max(0, layerIndex - 1);
    renderFields();
    changed();
  });
  for (const [id, delta] of [["layoutBack", -1], ["layoutFront", 1]]) {
    element(id).addEventListener("click", () => {
      const next = layerIndex + delta;
      if (next < 0 || next >= draft.layers.length) return;
      const [layer] = draft.layers.splice(layerIndex, 1);
      draft.layers.splice(next, 0, layer);
      layerIndex = next;
      renderFields();
      changed();
    });
  }

  function bindCanvas(canvas, key) {
    let drag;
    const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
    const point = (event, bounds) => ({
      x: (event.clientX - bounds.left) / bounds.width,
      y: (event.clientY - bounds.top) / bounds.height,
    });
    canvas.addEventListener("pointerdown", event => {
      if (event.button !== 0 || busy) return;
      const bounds = canvas.getBoundingClientRect();
      const start = point(event, bounds);
      const layer = draft.layers[layerIndex];
      const rect = { ...layer[key] };
      const right = rect.x + rect.width, bottom = rect.y + rect.height;
      const resize = Math.abs(start.x - right) <= 12 / bounds.width && Math.abs(start.y - bottom) <= 12 / bounds.height;
      if (!resize && (start.x < rect.x || start.x > right || start.y < rect.y || start.y > bottom)) return;
      drag = { start, bounds, layer, rect, resize, id: event.pointerId };
      canvas.setPointerCapture(event.pointerId);
    });
    canvas.addEventListener("pointermove", event => {
      if (!drag || drag.id !== event.pointerId) return;
      const { start, bounds, layer, rect, resize } = drag;
      const now = point(event, bounds);
      const dx = now.x - start.x, dy = now.y - start.y;
      layer[key] = resize ? {
        ...rect, width: clamp(rect.width + dx, 0.01, 1 - rect.x),
        height: clamp(rect.height + dy, 0.01, 1 - rect.y),
      } : {
        ...rect, x: clamp(rect.x + dx, 0, 1 - rect.width),
        y: clamp(rect.y + dy, 0, 1 - rect.height),
      };
      changed();
    });
    const finish = event => {
      if (!drag || drag.id !== event.pointerId) return;
      drag = null;
      renderFields();
    };
    canvas.addEventListener("pointerup", finish);
    canvas.addEventListener("lostpointercapture", finish);
  }
  bindCanvas(sourceCanvas, "source");
  bindCanvas(outputCanvas, "destination");
})();
