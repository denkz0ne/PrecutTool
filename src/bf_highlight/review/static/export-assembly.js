(() => {
  const get = id => document.getElementById(id);
  const library = get("assemblyLibraryRows");
  const track = get("assemblyTrack");
  const content = get("assemblyTimelineContent");
  const blocks = get("assemblyItems");
  const ruler = get("assemblyRuler");
  const playhead = get("assemblyPlayhead");
  const insertion = get("assemblyInsertion");
  const status = get("assemblyStatus");
  const exportButton = get("assemblyExport");
  const presetBox = get("assemblyPreset");
  const clipLayout = get("assemblyClipLayout");
  const canvasSize = get("assemblyCanvasSize");
  const fpsBox = get("assemblyFPS");
  const nameBox = get("assemblyName");
  const destination = get("assemblyDestination");
  const markerBox = get("assemblyMarkers");
  const zoomBox = get("assemblyZoom");
  const canvas = get("assemblyPreviewCanvas");
  const seek = get("assemblyPreviewTime");
  const play = get("assemblyPlay");
  const video = document.createElement("video");
  video.preload = "metadata";
  const fallback = {id: "0".repeat(32), revision: 1, preset: {name: "Vertical square", width: 1080, height: 1920}};
  const states = new Map();
  const events = {kill: "K", headshot: "HS", death: "D", first_blood: "FB", no_scope: "NS"};
  let current = null, activation = 0, preview = null, previewTicket = 0, animation = 0, drag = null;

  const route = id => "/api/projects/" + id + "/assembly";
  const rate = value => {
    const [n, d = 1] = String(value || "").split("/").map(Number);
    return n / d;
  };
  const time = (seconds, precision = 0) => {
    const scale = 10 ** precision;
    const value = Math.max(0, Math.round((seconds || 0) * scale)) / scale;
    return Math.floor(value / 60) + ":" + (value % 60).toFixed(precision).padStart(precision ? precision + 3 : 2, "0");
  };
  const clipLength = clip => clip ? Number(clip.end) - Number(clip.start) : 0;
  const sourceFor = clip => videos.find(video => video.id === clip?.video_id || video.source === clip?.source);
  const thumb = clip => {
    const id = sourceFor(clip)?.id;
    return id ? "/api/videos/" + id + "/thumbnail?time=" + Number(clip.start) : "";
  };
  const clipMap = () => new Map(projectItems().map(clip => [Number(clip.id), clip]));
  const layoutValue = item => item.preset_id + ":" + item.preset_revision;
  const defaultPreset = state => state.presets.find(record => record.id === state.draft.default_preset_id) || state.presets[0];
  const entryFor = (id, preset, inherits = true) => ({
    clip_id: id, preset_id: preset.id, preset_revision: preset.revision, preserve_frames: false, inherits_layout: inherits,
  });

  async function request(url, method = "GET", data) {
    const result = await fetch(url, {
      method,
      ...(data ? {headers: {"Content-Type": "application/json"}, body: JSON.stringify(data)} : {}),
    });
    const body = await result.json();
    if (!result.ok) {
      const detail = Array.isArray(body.detail) ? body.detail.map(item => item.msg).join(" ") : body.detail;
      throw new Error(detail || "VEGAS export request failed.");
    }
    return body;
  }

  function report(state, message, error = false) {
    state.message = message;
    state.error = error;
    if (state !== current) return;
    status.textContent = message;
    status.title = message;
    status.classList.toggle("assembly-error", error);
    exportButton.disabled = !state.draft?.items.length || state.exporting;
  }

  // Serializes saves per project so subsequent edits always use the committed revision.
  async function flush(state) {
    if (!state?.draft) return true;
    if (state.saving) return state.saving;
    state.saving = (async () => {
      while (state.saved !== state.changed) {
        const generation = state.changed;
        try {
          const saved = await request(route(state.id), "PUT", state.draft);
          state.draft.revision = saved.revision;
          state.saved = generation;
          report(state, "Saved");
        } catch (error) {
          report(state, "Unsaved · " + error.message, true);
          return false;
        }
      }
      return true;
    })();
    try { return await state.saving; }
    finally { state.saving = null; }
  }

  function change(state) {
    state.changed++;
    report(state, "Saving…");
    clearTimeout(state.timer);
    state.timer = setTimeout(() => flush(state), 140);
  }

  function storePosition(state) {
    try {
      localStorage.setItem("precut.export." + state.id, JSON.stringify(state.ui));
    } catch {}
  }

  function rememberPosition(state) {
    if (!state?.draft) return;
    state.ui.listScroll = library.scrollTop;
    state.ui.timelineScroll = track.scrollLeft;
    storePosition(state);
  }

  function leave() {
    if (!current) return;
    rememberPosition(current);
    flush(current);
    stopPreview();
    current = null;
  }

  function syncSelection(state) {
    exportSelection = new Set(state.draft.items.map(item => item.clip_id));
    state.marked = new Set(exportSelection);
    rememberReview();
  }

  function importReviewMarks(state) {
    const present = clipMap();
    const previous = state.marked;
    const marked = new Set([...exportSelection].map(Number));
    const old = state.draft.items;
    const kept = old.filter(item => !previous?.has(item.clip_id) || marked.has(item.clip_id));
    const known = new Set(kept.map(item => item.clip_id));
    for (const id of marked) {
      if (!known.has(id) && present.has(id) && !previous?.has(id) && kept.length < 400) {
        kept.push(entryFor(id, defaultPreset(state)));
      }
    }
    if (kept.length !== old.length || kept.some((item, index) => item !== old[index])) {
      state.draft.items = kept;
      change(state);
    }
    syncSelection(state);
  }

  async function enter(id) {
    leave();
    let state = states.get(id);
    if (!state) {
      let ui = {};
      try { ui = JSON.parse(localStorage.getItem("precut.export." + id) || "{}"); } catch {}
      state = {id, ui, changed: 0, saved: 0};
      states.set(id, state);
    }
    current = state;
    const visit = ++activation;
    report(state, "Loading…");
    try {
      if (!state.loading) {
        state.loading = Promise.all([state.draft || request(route(id)), request("/api/layouts")])
          .finally(() => { state.loading = null; });
      }
      const [draft, presets] = await state.loading;
      if (current !== state || activation !== visit) return;
      const isNew = !state.draft;
      state.draft = draft;
      state.presets = [...presets, fallback];
      if (!state.presets.some(record => record.id === draft.default_preset_id)) {
        const first = draft.items[0]?.preset_id;
        draft.default_preset_id = (state.presets.find(record => record.id === first) || state.presets[0]).id;
      }
      if (isNew && draft.items.some(item => item.preserve_frames)) {
        draft.items.forEach(item => { item.preserve_frames = false; });
        change(state);
      }
      // Apply only Review changes made since the desktop context was restored.
      if (isNew && draft.revision) state.marked = restoredExportSelection;
      importReviewMarks(state);
      state.ui.selected ??= draft.items[0]?.clip_id ?? null;
      state.scale = desktopScale();
      state.libraryKey = null;
      render(state, true);
      library.scrollTop = state.ui.listScroll || 0;
      track.scrollLeft = state.ui.timelineScroll || 0;
      report(state, state.saved === state.changed ? "Saved" : "Saving…");
      loadPreview(state);
    } catch (error) {
      report(state, error.message, true);
    }
  }

  function setSelected(state, id, offset) {
    if (state.ui.selected === id && offset === undefined) return;
    state.ui.selected = id;
    state.ui.offset = offset || 0;
    storePosition(state);
    highlight(state);
    loadPreview(state);
  }

  function editClip(state, id) {
    if (!clipMap().has(id)) return;
    setSelected(state, id);
    rememberPosition(state);
    setWorkspace("review");
    selectClip(id, true);
  }

  function toggleClip(state, id, checked, insertAt = state.draft.items.length) {
    const entries = state.draft.items;
    const index = entries.findIndex(item => item.clip_id === id);
    if (checked && index < 0) {
      if (entries.length >= 400) return report(state, "The export can contain up to 400 clips.", true);
      entries.splice(insertAt, 0, entryFor(id, defaultPreset(state)));
    } else if (!checked && index >= 0) {
      entries.splice(index, 1);
    } else return;
    syncSelection(state);
    storePosition(state);
    change(state);
    render(state, true);
  }

  function relocate(state, id, slot) {
    const oldIndex = state.draft.items.findIndex(item => item.clip_id === id);
    if (oldIndex < 0) return toggleClip(state, id, true, slot);
    const index = slot > oldIndex ? slot - 1 : slot;
    if (index === oldIndex) return;
    const [item] = state.draft.items.splice(oldIndex, 1);
    state.draft.items.splice(index, 0, item);
    change(state);
    render(state, true);
    blocks.querySelector('[data-id="' + id + '"]')?.focus({preventScroll: true});
  }

  function choices(select, values, chosen) {
    const key = JSON.stringify(values);
    if (select.dataset.options !== key) {
      select.replaceChildren(...values.map(([value, name]) => new Option(name, value)));
      select.dataset.options = key;
    }
    select.value = String(chosen ?? "");
  }

  function drawLibrary(state, clips) {
    const statusOptions = [["", "All statuses"], ["draft", "Draft"], ["candidate", "Maybe"], ["selected", "Picked"], ["used", "Exported"], ["rejected", "Rejected"], ["included", "In timeline"]];
    choices(get("assemblyStatusFilter"), statusOptions, state.ui.status);
    choices(get("assemblyEventFilter"), [["", "All events"], ...[...new Set(clips.flatMap(clip => (clip.kills || []).map(event => event.type)).filter(Boolean))].sort().map(type => [type, type.replaceAll("_", " ")])], state.ui.event);
    choices(get("assemblySourceFilter"), [["", "All source videos"], ...projectVideos().map(source => [source.source, fileName(source.source)])], state.ui.source);
    const search = get("assemblySearch");
    if (document.activeElement !== search) search.value = state.ui.search || "";
    const included = new Set(state.draft.items.map(item => item.clip_id));
    const query = String(state.ui.search || "").toLowerCase();
    const shown = clips.filter(clip =>
      (!state.ui.source || clip.source === state.ui.source) &&
      (!state.ui.status || (state.ui.status === "included" ? included.has(clip.id) : clip.status === state.ui.status || (state.ui.status === "used" && clip.export_count))) &&
      (!state.ui.event || (clip.kills || []).some(event => event.type === state.ui.event)) &&
      (!query || [clip.category, clip.tags, fileName(clip.source)].join(" ").toLowerCase().includes(query)));
    get("assemblyClipCount").textContent = clips.length + " clips in project";
    const header = document.createElement("div");
    header.className = "assembly-list-heading";
    header.innerHTML = "<span>In export</span><span>Clip / source</span><span>Events</span><span>Length</span>";
    renderVirtualRows(library, shown, 48 * desktopScale(), clip => {
      const row = document.createElement("div");
      const source = sourceFor(clip);
      row.className = "assembly-library-row";
      row.dataset.id = clip.id;
      row.classList.toggle("selected", clip.id === state.ui.selected);
      row.draggable = true;
      row.innerHTML = '<input type="checkbox"><button type="button" class="assembly-clip-name"><img loading="lazy" alt=""><span><strong></strong><small></small></span></button><span class="event-chips"></span><span class="assembly-length"></span>';
      const check = row.querySelector("input");
      check.checked = included.has(clip.id);
      check.setAttribute("aria-label", "Export " + clip.category);
      check.onchange = () => toggleClip(state, clip.id, check.checked);
      const title = row.querySelector("button");
      row.onclick = event => { if (event.target !== check) setSelected(state, clip.id); };
      row.ondblclick = event => { if (event.target !== check) editClip(state, clip.id); };
      title.onkeydown = event => {
        if (event.key === "Enter" && event.shiftKey) editClip(state, clip.id);
      };
      row.querySelector("strong").textContent = clip.category;
      row.querySelector("small").textContent = fileName(clip.source);
      row.querySelector(".event-chips").innerHTML = eventSummary(clip);
      row.querySelector(".assembly-length").textContent = time(clipLength(clip));
      const image = row.querySelector("img");
      if (source) image.src = thumb(clip);
      image.onerror = () => image.removeAttribute("src");
      addDrag(row, state, clip.id);
      return row;
    }, header);
    if (!shown.length) {
      const empty = document.createElement("p");
      empty.className = "assembly-empty";
      empty.textContent = "No clips match these filters.";
      library.append(empty);
    }
  }

  function previewLayout(state, clipId) {
    const item = state.draft.items.find(row => row.clip_id === clipId);
    return item || entryFor(clipId, defaultPreset(state));
  }

  function highlight(state) {
    const id = state.ui.selected;
    const clip = state.byId?.get(id);
    for (const node of [...library.querySelectorAll("[data-id]"), ...blocks.children]) {
      const selected = Number(node.dataset.id) === id;
      node.classList.toggle("selected", selected);
      const button = node.matches("button") ? node : node.querySelector("button");
      button?.setAttribute("aria-pressed", String(selected));
    }
    get("assemblyPreviewTitle").textContent = clip?.category || "Select a clip to preview";
    const item = clip && previewLayout(state, id);
    const defaultRecord = defaultPreset(state);
    const options = [["", "Project default · " + defaultRecord.preset.name],
      ...state.presets.map(record => [record.id + ":" + record.revision, record.preset.name])];
    const value = item && !item.inherits_layout ? layoutValue(item) : "";
    if (value && !options.some(([key]) => key === value)) options.push([value, "Saved layout · revision " + item.preset_revision]);
    choices(clipLayout, options, value);
    clipLayout.disabled = !item || !state.draft.items.some(row => row.clip_id === id);
    updateClock(state);
  }

  function drawSettings(state) {
    const draft = state.draft;
    const preset = defaultPreset(state).preset;
    choices(presetBox, state.presets.map(record => [record.id, record.preset.name]), draft.default_preset_id);
    const canvasOptions = [["", preset.width + " × " + preset.height + " · From layout"]];
    for (const factor of [0.5, 0.75, 1.25, 1.5, 2]) {
      const w = preset.width * factor, h = preset.height * factor;
      if (Number.isInteger(w) && Number.isInteger(h) && Math.min(w, h) >= 16 && Math.max(w, h) <= 8192) {
        canvasOptions.push([w + "x" + h, w + " × " + h]);
      }
    }
    const size = draft.output_width ? draft.output_width + "x" + draft.output_height : "";
    if (size && !canvasOptions.some(([key]) => key === size)) canvasOptions.push([size, size.replace("x", " × ")]);
    choices(canvasSize, canvasOptions, size);
    const available = draft.items.map(item => Number(sourceFor(state.byId.get(item.clip_id))?.fps));
    const auto = available.length && available.every(n => n > 0) ? Math.min(...available) : 0;
    state.outputRate = rate(draft.fps) || auto;
    const rates = ["24", "25", "30000/1001", "30", "48", "50", "60000/1001", "60", "100", "120"];
    if (draft.fps && !rates.includes(draft.fps)) rates.push(draft.fps);
    choices(fpsBox, [["", auto ? "Auto · " + Number(auto.toFixed(2)) + " fps" : "Auto · lowest source FPS"],
      ...rates.map(value => [value, Number(rate(value).toFixed(2)) + " fps"])], draft.fps);
    const project = activeProject();
    nameBox.placeholder = project?.name || "VEGAS project";
    destination.placeholder = project?.effective_paths?.export_dir || project?.export_dir || "exports";
    if (document.activeElement !== nameBox) nameBox.value = draft.project_name || "";
    if (document.activeElement !== destination) destination.value = draft.destination || "";
    markerBox.checked = draft.markers;
  }

  function render(state, forceLibrary = false) {
    if (state !== current || !state.draft) return;
    const clips = projectItems();
    state.byId = clipMap();
    drawSettings(state);
    const scale = desktopScale();
    const signature = JSON.stringify([scale, state.ui.search, state.ui.source, state.ui.event, state.ui.status, clips,
      state.draft.items.map(item => item.clip_id)]);
    if (forceLibrary || state.libraryKey !== signature) {
      state.libraryKey = signature;
      drawLibrary(state, clips);
    }
    const timelineKey = JSON.stringify([scale, state.ui.zoom, track.clientWidth, state.outputRate,
      state.draft.items.map(item => state.byId.get(item.clip_id) || item.clip_id)]);
    if (state.timelineKey !== timelineKey) {
      state.timelineKey = timelineKey;
      drawTimeline(state);
    }
    highlight(state);
    exportButton.disabled = !state.draft.items.length || state.exporting;
  }

  function drawTimeline(state) {
    let sourceDuration = 0, end = 0;
    const fps = state.outputRate;
    state.spans = state.draft.items.map(item => {
      const clip = state.byId.get(item.clip_id);
      const start = end;
      sourceDuration += clip ? clipLength(clip) : 1;
      end = fps ? Math.round(sourceDuration * fps) / fps : sourceDuration;
      return {id: item.clip_id, clip, start, end};
    });
    state.duration = end;
    const width = Math.max(100, track.clientWidth);
    const zoom = Number(state.ui.zoom || 1);
    const perSecond = width / Math.max(end, 1) * zoom;
    state.perSecond = perSecond;
    const canvasWidth = Math.max(width, end * perSecond);
    content.style.width = canvasWidth + "px";
    zoomBox.value = zoom;
    const roughStep = 82 / perSecond;
    const power = 10 ** Math.floor(Math.log10(roughStep));
    const step = ([1, 2, 5, 10].find(unit => unit * power >= roughStep) || 10) * power;
    const ticks = [];
    for (let second = 0; second * perSecond < canvasWidth; second += step) {
      const tick = document.createElement("span");
      tick.style.left = second * perSecond + "px";
      tick.textContent = time(second, step < 1 ? 2 : 0);
      ticks.push(tick);
    }
    ruler.replaceChildren(...ticks);
    ruler.style.backgroundSize = (step * perSecond / 5) + "px 6px";
    const nodes = state.spans.map((span, index) => {
      const clip = span.clip;
      const node = document.createElement("button");
      node.type = "button";
      node.className = "assembly-block";
      node.dataset.id = span.id;
      node.style.left = span.start * perSecond + "px";
      node.style.width = Math.max(1, (span.end - span.start) * perSecond) + "px";
      const title = clip?.category || "Missing clip " + span.id;
      node.title = title + " · " + time(span.start, 1) + " – " + time(span.end, 1) + " · Double-click to review";
      node.setAttribute("aria-label", title);
      const image = document.createElement("img");
      image.alt = "";
      image.loading = "lazy";
      if (clip && thumb(clip)) image.src = thumb(clip);
      image.onerror = () => image.removeAttribute("src");
      const label = document.createElement("strong");
      label.textContent = title;
      const length = document.createElement("small");
      length.textContent = time(span.end - span.start, 1);
      node.append(image, label, length);
      for (const event of clip?.kills || []) {
        const position = Number(event.time ?? event.timestamp);
        if (!Number.isFinite(position) || position < clip.start || position >= clip.end) continue;
        const seconds = position - clip.start;
        const offset = fps ? Math.min(span.end - span.start - 1 / fps, Math.round(seconds * fps) / fps) : seconds;
        const mark = document.createElement("span");
        const kind = String(event.type || "event").toLowerCase();
        mark.className = "assembly-event " + kind.replace(/[^a-z_]/g, "");
        mark.style.left = Math.max(0, offset * perSecond) + "px";
        mark.textContent = events[kind] || kind.slice(0, 3).toUpperCase();
        mark.title = kind.replaceAll("_", " ") + " · " + time(span.start + offset, 1);
        node.append(mark);
      }
      node.onclick = () => setSelected(state, span.id);
      node.ondblclick = () => editClip(state, span.id);
      node.onkeydown = event => {
        if (event.key === "Delete") toggleClip(state, span.id, false);
        else if (event.key === "Enter" && event.shiftKey) editClip(state, span.id);
        else if (event.altKey && ["ArrowLeft", "ArrowRight"].includes(event.key)) {
          event.preventDefault();
          relocate(state, span.id, Math.max(0, Math.min(state.spans.length, index + (event.key === "ArrowLeft" ? -1 : 2))));
        }
      };
      addDrag(node, state, span.id);
      return node;
    });
    blocks.replaceChildren(...nodes);
    get("exportWorkspaceHeading").textContent = (activeProject()?.name || "") + " · " + state.spans.length + " clips · " + time(end);
  }

  function addDrag(node, state, id) {
    node.draggable = true;
    node.ondragstart = event => {
      drag = {state, id};
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", String(id));
    };
    node.ondragend = () => { drag = null; insertion.hidden = true; };
  }
  function dropSlot(event) {
    const position = (event.clientX - content.getBoundingClientRect().left) / current.perSecond;
    const slot = current.spans.findIndex(span => position < (span.start + span.end) / 2);
    return slot < 0 ? current.spans.length : slot;
  }
  track.addEventListener("dragover", event => {
    if (!drag || drag.state !== current) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
    const bounds = track.getBoundingClientRect();
    if (event.clientX > bounds.right - 28) track.scrollLeft += 22;
    else if (event.clientX < bounds.left + 28) track.scrollLeft -= 22;
    const slot = dropSlot(event);
    insertion.style.left = (current.spans[slot]?.start ?? current.duration) * current.perSecond + "px";
    insertion.hidden = false;
  });
  track.addEventListener("dragleave", event => {
    if (!track.contains(event.relatedTarget)) insertion.hidden = true;
  });
  track.addEventListener("drop", event => {
    if (!drag || drag.state !== current) return;
    event.preventDefault();
    const {id} = drag;
    drag = null;
    insertion.hidden = true;
    relocate(current, id, dropSlot(event));
  });
  ruler.onclick = event => {
    if (!current?.spans.length) return;
    const position = Math.max(0, (event.clientX - content.getBoundingClientRect().left) / current.perSecond);
    const span = current.spans.find(row => position < row.end) || current.spans.at(-1);
    setSelected(current, span.id, Math.min(Math.max(0, position - span.start), clipLength(span.clip)));
  };

  function updateClock(state) {
    const clip = state.byId?.get(state.ui.selected);
    const offset = Math.min(clipLength(clip), Math.max(0, state.ui.offset || 0));
    const span = state.spans?.find(row => row.id === state.ui.selected);
    get("assemblyTimelineTime").textContent = time((span?.start || 0) + (span ? offset : 0), 1) + " / " + time(state.duration, 1);
    get("assemblyClipTime").textContent = time(offset, 1);
    get("assemblyClipDuration").textContent = time(clipLength(clip), 1);
    playhead.hidden = !span;
    if (span) playhead.style.left = Math.min(span.end, span.start + offset) * state.perSecond + "px";
  }

  function stopPreview(clearSource = true) {
    previewTicket++;
    preview = null;
    video.pause();
    cancelAnimationFrame(animation);
    seek.disabled = true;
    play.disabled = true;
    get("assemblyPrevious").disabled = true;
    get("assemblyNext").disabled = true;
    canvas.hidden = true;
    if (clearSource && video.hasAttribute("src")) {
      video.removeAttribute("src");
      video.load();
    }
  }

  function paint() {
    if (!preview || video.readyState < 2 || video.seeking) return;
    const {state, item, scale, clip} = preview;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#000";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    function draw(mapping, opacity, blur) {
      const s = mapping.source, out = mapping.destination;
      ctx.save();
      ctx.globalAlpha = opacity;
      if (blur) ctx.filter = "blur(10px)";
      ctx.drawImage(video, s.x, s.y, s.width, s.height,
        out.x * scale, out.y * scale, out.width * scale, out.height * scale);
      ctx.restore();
    }
    if (item.background) draw(item.background, 1, item.background_mode === "main_blur");
    for (const layer of item.layers) draw(layer, layer.opacity, false);
    canvas.hidden = false;
    get("assemblyPreviewStatus").textContent = "";
    state.ui.offset = Math.max(0, Math.min(clipLength(clip), video.currentTime - clip.start));
    seek.value = state.ui.offset;
    updateClock(state);
  }

  function seekVideo(seconds) {
    if (!preview || video.readyState < 1) return;
    const {state, clip} = preview;
    state.ui.offset = Math.max(0, Math.min(clipLength(clip), seconds));
    const target = Math.min(clip.end - Math.min(0.001, clipLength(clip) / 2), clip.start + state.ui.offset);
    if (Math.abs(video.currentTime - target) < 0.0001) paint();
    else video.currentTime = target;
    updateClock(state);
  }

  function ready() {
    if (!preview) return;
    seek.disabled = play.disabled = get("assemblyPrevious").disabled = get("assemblyNext").disabled = false;
    seekVideo(preview.state.ui.offset || 0);
  }

  async function loadPreview(state) {
    const clip = state.byId?.get(state.ui.selected);
    const source = sourceFor(clip);
    stopPreview(false);
    const note = get("assemblyPreviewStatus");
    if (!clip || !source) { note.textContent = ""; return; }
    const ticket = previewTicket;
    note.textContent = "Loading preview…";
    try {
      const item = previewLayout(state, clip.id);
      const layout = state.presets.find(record => record.id === item.preset_id && record.revision === item.preset_revision)
        || (await request("/api/layouts/" + item.preset_id + "/revisions/" + item.preset_revision));
      const base = defaultPreset(state).preset;
      const matches = layout.preset.width * base.height === layout.preset.height * base.width;
      const draft = { ...state.draft, items: [item], markers: false,
        fps: state.draft.fps || (Number(source.fps) > 0 ? null : "30") };
      if (!matches) { draft.output_width = null; draft.output_height = null; }
      else { draft.output_width ||= base.width; draft.output_height ||= base.height; }
      const plan = await request(route(state.id) + "/preflight", "POST", draft);
      if (ticket !== previewTicket) return;
      if (plan.items[0].missing) throw new Error("Source media is missing.");
      const scale = Math.min(1, 720 / Math.max(plan.width, plan.height));
      canvas.width = Math.round(plan.width * scale);
      canvas.height = Math.round(plan.height * scale);
      seek.max = clipLength(clip);
      preview = {state, item: plan.items[0], scale, clip};
      const url = "/media/video/" + source.id;
      if (video.getAttribute("src") !== url) video.src = url;
      else if (video.readyState >= 1) ready();
    } catch (error) {
      if (ticket === previewTicket) note.textContent = error.message;
    }
  }

  video.addEventListener("loadedmetadata", ready);
  video.addEventListener("seeked", paint);
  video.addEventListener("loadeddata", paint);
  get("showLayouts").addEventListener("click", () => video.pause());
  video.addEventListener("error", () => {
    if (preview) get("assemblyPreviewStatus").textContent = "Could not decode the clip.";
  });
  video.addEventListener("play", () => {
    play.textContent = "❙❙";
    play.setAttribute("aria-label", "Pause clip");
    function tick() {
      if (!preview || video.paused) return;
      if (video.currentTime >= preview.clip.end) {
        video.pause();
        seekVideo(clipLength(preview.clip));
        return;
      }
      paint();
      animation = requestAnimationFrame(tick);
    }
    cancelAnimationFrame(animation);
    animation = requestAnimationFrame(tick);
  });
  video.addEventListener("pause", () => {
    play.textContent = "▶";
    play.setAttribute("aria-label", "Play clip");
    if (preview) storePosition(preview.state);
  });
  play.onclick = () => {
    if (!preview) return;
    if (!video.paused) { video.pause(); return; }
    if (video.currentTime >= preview.clip.end - 0.015) seekVideo(0);
    video.play().catch(error => { get("assemblyPreviewStatus").textContent = error.message; });
  };
  seek.oninput = () => seekVideo(Number(seek.value));
  seek.onchange = () => { if (current) storePosition(current); };
  for (const [id, direction] of [["assemblyPrevious", -1], ["assemblyNext", 1]]) {
    get(id).onclick = () => {
      if (!preview) return;
      video.pause();
      const fps = Number(sourceFor(preview.clip)?.fps) || preview.state.outputRate || 30;
      seekVideo(video.currentTime - preview.clip.start + direction / fps);
      storePosition(preview.state);
    };
  }

  function zoomTo(zoom) {
    if (!current?.draft) return;
    const center = (track.scrollLeft + track.clientWidth / 2) / current.perSecond;
    current.ui.zoom = Math.max(0.25, Math.min(8, zoom));
    render(current);
    track.scrollLeft = zoom === 1 ? 0 : center * current.perSecond - track.clientWidth / 2;
    rememberPosition(current);
  }
  zoomBox.oninput = () => zoomTo(Number(zoomBox.value));
  get("assemblyZoomOut").onclick = () => zoomTo(Number(zoomBox.value) / 1.3);
  get("assemblyZoomIn").onclick = () => zoomTo(Number(zoomBox.value) * 1.3);
  get("assemblyZoomFit").onclick = () => zoomTo(1);
  track.addEventListener("scroll", () => { if (current) rememberPosition(current); }, {passive: true});
  library.addEventListener("scroll", () => {
    if (!current?.draft) return;
    if (library.scrollTop !== current.libraryScroll) {
      current.libraryScroll = library.scrollTop;
      drawLibrary(current, projectItems());
    }
    rememberPosition(current);
  }, {passive: true});
  new ResizeObserver(() => { if (current?.draft) render(current); }).observe(track);

  for (const [id, key] of [["assemblySearch", "search"], ["assemblyEventFilter", "event"], ["assemblySourceFilter", "source"], ["assemblyStatusFilter", "status"]]) {
    get(id).addEventListener(id === "assemblySearch" ? "input" : "change", event => {
      if (!current?.draft) return;
      current.ui[key] = event.target.value;
      library.scrollTop = 0;
      storePosition(current);
      render(current, true);
    });
  }
  presetBox.onchange = () => {
    const state = current;
    if (!state?.draft) return;
    state.draft.default_preset_id = presetBox.value;
    state.draft.output_width = state.draft.output_height = null;
    const preset = defaultPreset(state);
    state.draft.items = state.draft.items.map(item => item.inherits_layout ? entryFor(item.clip_id, preset) : item);
    change(state);
    render(state);
    loadPreview(state);
  };
  clipLayout.onchange = () => {
    const state = current;
    const index = state?.draft.items.findIndex(row => row.clip_id === state.ui.selected);
    if (index == null || index < 0) return;
    const record = state.presets.find(preset => preset.id + ":" + preset.revision === clipLayout.value);
    if (clipLayout.value && !record) return;
    state.draft.items[index] = entryFor(state.ui.selected, record || defaultPreset(state), !record);
    change(state);
    render(state);
    loadPreview(state);
  };
  canvasSize.onchange = () => {
    if (!current?.draft) return;
    const [w, h] = canvasSize.value.split("x").map(Number);
    current.draft.output_width = w || null;
    current.draft.output_height = h || null;
    change(current);
    loadPreview(current);
  };
  for (const [control, key] of [[fpsBox, "fps"], [nameBox, "project_name"], [destination, "destination"], [markerBox, "markers"]]) {
    control.addEventListener(control === nameBox || control === destination ? "input" : "change", () => {
      if (!current?.draft) return;
      const value = control === markerBox ? control.checked : control.value.trim() || null;
      if (current.draft[key] === value) return;
      current.draft[key] = value;
      change(current);
      if (control === fpsBox) render(current);
    });
  }
  destination.addEventListener("change", () => destination.dispatchEvent(new Event("input")));

  exportButton.onclick = async () => {
    const state = current;
    if (!state?.draft.items.length || state.exporting) return;
    state.exporting = true;
    try {
      if (!await flush(state)) return;
      const preset = defaultPreset(state).preset;
      const payload = structuredClone(state.draft);
      payload.output_width ||= preset.width;
      payload.output_height ||= preset.height;
      report(state, "Checking VEGAS export…");
      const plan = await request(route(state.id) + "/preflight", "POST", payload);
      if (!plan.plan_id) {
        const unavailable = plan.items.filter(item => item.missing).map(item => item.name);
        throw new Error(unavailable.length ? "Missing sources: " + unavailable.join(", ") : "A clip has no visible video layer.");
      }
      report(state, "Creating VEGAS project…");
      const result = await request(route(state.id) + "/export", "POST", {draft: payload, plan_id: plan.plan_id});
      report(state, "Saved · " + fileName(result.veg_path));
      if (current === state) {
        await loadData(true);
        if (get("exportHistoryDetails").open) await loadVegasExportHistory();
      }
    } catch (error) {
      report(state, error.message, true);
    } finally {
      state.exporting = false;
      if (current === state) exportButton.disabled = !state.draft.items.length;
    }
  };
  window.renderUnifiedExport = () => {
    if (desktopWorkspace !== "export" || !activeProjectId) { leave(); return; }
    if (!desktopContextReady) return;
    if (current?.id !== activeProjectId) { enter(activeProjectId); return; }
    if (!current.draft) return;
    const previous = current.byId?.get(current.ui.selected);
    render(current);
    const updated = current.byId.get(current.ui.selected);
    if (preview && (previous?.start !== updated?.start || previous?.end !== updated?.end)) loadPreview(current);
  };
  window.flushUnifiedExport = () => Promise.all([...states.values()].map(flush));
  window.renderUnifiedExport();
})();
