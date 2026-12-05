/* Desktop presentation around the existing review, detection and VEGAS operations. */
const desktopIcons = {
  projects: "M3 6h6l2 2h10v12H3z",
  review: "M7 4l13 8-13 8z",
  export: "M12 15V3m-5 5 5-5 5 5M4 14v7h16v-7",
  settings:
    "M9 3h6l1 4 4 1v6l-4 1-1 5H9l-1-5-4-1V8l4-1z M9 12a3 3 0 1 0 6 0a3 3 0 1 0-6 0",
};
function desktopIcon(name) {
  return `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${desktopIcons[name] || desktopIcons.projects}"/></svg>`;
}
let desktopProfile;
try {
  desktopProfile = JSON.parse(
    localStorage.getItem("precut.desktop.v1") || "{}",
  );
} catch {
  desktopProfile = {};
}
if (
  !desktopProfile ||
  typeof desktopProfile !== "object" ||
  Array.isArray(desktopProfile)
)
  desktopProfile = {};
desktopProfile.projects ||= {};
let desktopWorkspace = ["review", "projects", "export", "settings"].includes(
    desktopProfile.workspace,
  )
    ? desktopProfile.workspace
    : "review",
  settingsCategory = desktopProfile.settingsCategory || "matches";
let desktopContextReady = false;
let desktopRestoredProject = null,
  desktopRestoring = false,
  pendingSeek = null,
  matchExpanded = false,
  timelineSource = null,
  timelineEvents = [],
  desktopMessage = "Ready";
let sourceStateFilter = "all",
  clipTableQuery = "",
  clipTableSort = "start",
  clipTableDescending = false;
let desktopPreviewScale = null;
function desktopScale() {
  return Number(
    document.documentElement.style.getPropertyValue("--ui-scale") ||
      appSettings.ui_scale ||
      1,
  );
}
let exportFilters = { source: "", map: "", event: "", search: "" };
const sourceDetectionState = detectionFor;
detectionFor = function (video) {
  const detection = sourceDetectionState(video);
  return detection?.state === "proposal_ready" &&
    video?.proposal_status === "applied"
    ? { ...detection, state: "complete" }
    : detection;
};
const desktopBase = {
  render,
  loadData,
  renderEditor,
  renderTimeline,
  renderSettingsView,
  selectVideo,
  selectClip,
  renderClipExportActions,
  renderVideoMatchPanel,
  refreshDetectionQueueStatus,
};

let desktopContextTimer = null;
let desktopContextWrite = Promise.resolve();
function pushDesktopContext(keepalive = false) {
  const snapshot = JSON.stringify({ context: desktopProfile });
  desktopContextWrite = desktopContextWrite
    .catch(() => {})
    .then(async () => {
      const response = await fetch("/api/ui-context", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: snapshot,
        keepalive: keepalive && new Blob([snapshot]).size <= 60000,
      });
      if (!response.ok) throw new Error("Review context could not be saved");
      return response.json();
    });
  return desktopContextWrite;
}
function storeDesktopProfile() {
  desktopProfile.workspace = desktopWorkspace;
  desktopProfile.settingsCategory = settingsCategory;
  try {
    localStorage.setItem("precut.desktop.v1", JSON.stringify(desktopProfile));
  } catch {
    /* A full profile must not interrupt editing. */
  }
  if (desktopContextReady) {
    clearTimeout(desktopContextTimer);
    desktopContextTimer = setTimeout(
      () => pushDesktopContext().catch(() => {}),
      200,
    );
  }
}
function rememberReview() {
  if (!desktopContextReady || desktopRestoring || !activeProjectId) return;
  const context = (desktopProfile.projects[String(activeProjectId)] ||= {
    videos: {},
  });
  context.videos ||= {};
  if (currentSource)
    context.videos[currentSource] = {
      clipId: activeId,
      time:
        pendingSeek?.source === currentSource
          ? pendingSeek.time
          : Number(player.currentTime || 0),
    };
  Object.assign(context, {
    source: currentSource,
    clipId: activeId,
    query: videoSearch.value,
    mediaMode,
    sourceStateFilter,
    clipTableQuery,
    clipTableSort,
    clipTableDescending,
    clipStatuses: [...clipStatusFilters],
    exportSelection: [...exportSelection],
    exportFilters,
    sourceScroll: videoList.scrollTop,
    clipScroll: clipList.scrollTop,
  });
  storeDesktopProfile();
}
function restoreReviewContext() {
  const context = desktopProfile.projects[String(activeProjectId)];
  desktopRestoring = true;
  if (context) {
    videoSearch.value = context.query || "";
    mediaMode = context.mediaMode || "videos";
    sourceStateFilter = context.sourceStateFilter || "all";
    clipTableQuery = context.clipTableQuery || "";
    clipTableSort = context.clipTableSort || "start";
    clipTableDescending = !!context.clipTableDescending;
    clipStatusFilters = new Set(
      context.clipStatuses || ["draft", "candidate", "selected", "used", "rejected"],
    );
    exportSelection = new Set(
      (context.exportSelection || []).filter((id) =>
        projectItems().some((clip) => clip.id === id),
      ),
    );
    exportFilters = context.exportFilters || {
      source: "",
      map: "",
      event: "",
      search: "",
    };
    if (projectVideos().some((video) => video.source === context.source))
      currentSource = context.source;
    const videoContext = context.videos?.[currentSource];
    const clip = sourceItems().find(
      (item) => item.id === (videoContext?.clipId ?? context.clipId),
    );
    activeId = clip?.id ?? sourceItems()[0]?.id ?? null;
    workStart = Number(clip?.start || 0);
    workEnd = Number(clip?.end || currentVideo()?.duration || 1);
    pendingSeek = {
      source: currentSource,
      time: Number(videoContext?.time || 0),
    };
  }
  if (!context) {
    const clip = activeItem();
    workStart = Number(clip?.start || 0);
    workEnd = Number(clip?.end || currentVideo()?.duration || 1);
  }
  document.getElementById("sourceStateFilter").value = sourceStateFilter;
  document.getElementById("clipTableSearch").value = clipTableQuery;
  render();
  videoList.scrollTop = context?.sourceScroll || 0;
  clipList.scrollTop = context?.clipScroll || 0;
  if (pendingSeek && player.readyState >= 1) {
    player.currentTime = clampTime(pendingSeek.time);
    pendingSeek = null;
  }
  desktopRestoring = false;
}
function applyDesktopScale() {
  const scale = Math.max(
    0.8,
    Math.min(1.5, Number(desktopPreviewScale ?? appSettings.ui_scale ?? 1)),
  );
  document.documentElement.style.removeProperty("zoom");
  document.documentElement.style.setProperty("--ui-scale", String(scale));
  const scaleLabel = document.getElementById("statusScaleValue");
  if (scaleLabel) scaleLabel.textContent = `${Math.round(scale * 100)}%`;
  app.classList.toggle("compact-layout", innerWidth / scale <= 1278);
  app.classList.toggle("short-layout", innerHeight / scale <= 760);
  app.classList.toggle("narrow-layout", innerWidth / scale <= 1050);
  const tableHeight = Math.min(
    desktopProfile.clipHeight || 216,
    Math.max(118, (innerHeight / scale - 27) * 0.26),
  );
  app.style.setProperty("--clip-pane-height", `${tableHeight / 12}rem`);
}
function setWorkspace(name) {
  rememberReview();
  player.pause();
  desktopWorkspace = name;
  app.classList.remove(
    "project-mode",
    "settings-mode",
    "export-mode",
    "compact-media-open",
    "compact-inspector-open",
  );
  if (name !== "review")
    app.classList.add(`${name === "projects" ? "project" : name}-mode`);
  document.getElementById("projectList").hidden = name !== "projects";
  document.getElementById("projectListHeader").hidden = name !== "projects";
  document.getElementById("settingsNav").hidden = name !== "settings";
  document.getElementById("exportOptions").hidden = name !== "export";
  syncRailButtons();
  render();
  storeDesktopProfile();
  if (name === "projects") autoRefreshProjectRenders();
  if (name === "export") {
    renderExportWorkspace();
    loadVegasExportHistory();
  }
}
syncRailButtons = function () {
  showLeft.classList.toggle("active", desktopWorkspace === "review");
  showProject.classList.toggle("active", desktopWorkspace === "projects");
  showSettings.classList.toggle("active", desktopWorkspace === "settings");
  document
    .getElementById("showExport")
    .classList.toggle("active", desktopWorkspace === "export");
  [
    showLeft,
    showProject,
    showSettings,
    document.getElementById("showExport"),
  ].forEach((button) =>
    button.setAttribute(
      "aria-current",
      button.classList.contains("active") ? "page" : "false",
    ),
  );
  inspectorTitle.textContent =
    desktopWorkspace === "projects"
      ? "Project settings"
      : desktopWorkspace === "export"
        ? "Export options"
        : "Clip inspector";
  inspectorSubtitle.textContent = "";
};
showEditor = function () {
  desktopWorkspace = "review";
  app.classList.remove(
    "project-mode",
    "settings-mode",
    "export-mode",
    "compact-media-open",
    "compact-inspector-open",
  );
  document.getElementById("exportOptions").hidden = true;
  document.getElementById("projectList").hidden = true;
  document.getElementById("projectListHeader").hidden = true;
  document.getElementById("settingsNav").hidden = true;
  syncRailButtons();
  storeDesktopProfile();
};
toggleCompactDrawer = function (which) {
  const name =
    which === "media" ? "compact-media-open" : "compact-inspector-open";
  app.classList.toggle(name);
  app.classList.remove(
    which === "media" ? "compact-inspector-open" : "compact-media-open",
  );
};

function buildDesktopWorkspaces() {
  const navigation = document.querySelector(".rail-nav");
  showProject.innerHTML = `<span class="rail-icon">${desktopIcon("projects")}</span><span>Projects</span>`;
  showLeft.innerHTML = `<span class="rail-icon">${desktopIcon("review")}</span><span>Review</span>`;
  showSettings.innerHTML = `<span class="rail-icon">${desktopIcon("settings")}</span><span>Settings</span>`;
  const exportNav = document.createElement("button");
  exportNav.id = "showExport";
  exportNav.className = "rail-button";
  exportNav.innerHTML = `<span class="rail-icon">${desktopIcon("export")}</span><span>Export</span>`;
  const layoutNav = document.getElementById("showLayouts");
  navigation.replaceChildren(showProject, showLeft, exportNav, layoutNav, showSettings);
  showProject.onclick = () => setWorkspace("projects");
  showLeft.onclick = () => setWorkspace("review");
  showSettings.onclick = () => setWorkspace("settings");
  exportNav.onclick = () => setWorkspace("export");
  showRight.className = "pane-toggle";
  showRight.innerHTML = "Inspector";
  showRight.onclick = () => toggleCompactDrawer("inspector");
  document.querySelector(".toolbar-right").append(showRight);
  const sourceToggle = document.createElement("button");
  sourceToggle.className = "pane-toggle";
  sourceToggle.id = "toggleSources";
  sourceToggle.textContent = "Sources";
  sourceToggle.onclick = () => toggleCompactDrawer("media");
  document.getElementById("clipToolbar").prepend(sourceToggle);
  const sourceFilter = document.createElement("select");
  sourceFilter.id = "sourceStateFilter";
  sourceFilter.setAttribute("aria-label", "Source review state");
  sourceFilter.innerHTML =
    '<option value="all">All videos</option><option value="new">Unreviewed</option><option value="in_progress">In review</option><option value="done">Reviewed</option><option value="failed">Detection errors</option>';
  sourceFilter.onchange = () => {
    sourceStateFilter = sourceFilter.value;
    videoList.scrollTop = 0;
    renderVideoList();
    rememberReview();
  };
  document.querySelector(".search-row").append(sourceFilter);
  const reviewStates = document.createElement("div");
  reviewStates.id = "reviewStatusFilters";
  reviewStates.className = "clip-status-filters";
  reviewStates.innerHTML = ["draft", "candidate", "selected", "used", "rejected"]
    .map((state) => `<button data-filter-state="${state}">${state}</button>`)
    .join("");
  reviewStates
    .querySelectorAll("button")
    .forEach(
      (button) =>
        (button.onclick = () =>
          toggleClipStatusFilter(button.dataset.filterState)),
    );
  document.querySelector(".search-row").append(reviewStates);
  const clipControls = document.createElement("div");
  clipControls.id = "reviewClipControls";
  clipControls.hidden = true;
  clipControls.innerHTML = `<select id="reviewTagFilter" aria-label="Filter clips by tag"><option value="">All tags</option></select>
    <div class="review-clip-selection"><button id="selectFilteredReviewClips">Select filtered</button><button id="clearReviewClipSelection">Clear</button><span id="reviewClipSelectionCount" aria-live="polite"></span></div>`;
  document.querySelector(".search-row").append(clipControls);
  document.getElementById("reviewTagFilter").onchange = () => {
    videoList.scrollTop = 0;
    renderVideoList();
  };
  document.getElementById("selectFilteredReviewClips").onclick = () => {
    filteredReviewClips().forEach(clip => exportSelection.add(clip.id));
    renderVideoList();
  };
  document.getElementById("clearReviewClipSelection").onclick = () => {
    reviewSelectionAnchor = null;
    clearMarkedClips();
  };
  const reviewClips = document.querySelector(".work-spacer");
  reviewClips.className = "review-clips";
  reviewClips.innerHTML =
    '<div class="clip-resizer" role="separator" tabindex="0" aria-label="Resize clip table"></div><div class="clip-table-heading"><span>Clips in this video</span><input id="clipTableSearch" type="search" placeholder="Filter clips…" aria-label="Filter clips in this video"></div><div class="table-header"><span></span><button data-sort="category">Name ↕</button><span>Events</span><button data-sort="start">Start ↕</button><button data-sort="end">End ↕</button><span>Duration</span><button data-sort="status">State ↕</button><span></span></div>';
  reviewClips.append(clipList);
  clipList.setAttribute("role", "listbox");
  clipList.setAttribute("aria-label", "Clips in this video");
  document.getElementById("clipTableSearch").oninput = (event) => {
    clipTableQuery = event.target.value;
    clipList.scrollTop = 0;
    renderClipList();
    rememberReview();
  };
  reviewClips.querySelectorAll("[data-sort]").forEach(
    (button) =>
      (button.onclick = () => {
        clipTableDescending =
          clipTableSort === button.dataset.sort ? !clipTableDescending : false;
        clipTableSort = button.dataset.sort;
        renderClipList();
        rememberReview();
      }),
  );
  const inspector = document.getElementById("clipInspector"),
    nameField = category.closest(".field"),
    matchPanel = document.getElementById("videoMatchPanel");
  inspector.prepend(nameField);
  matchPanel.className = "match-compact";
  nameField.after(matchPanel);
  const duration = document.createElement("div");
  duration.id = "inspectorDuration";
  duration.className = "inspector-duration";
  inspector.querySelector(".two").after(duration);
  const eventList = document.createElement("div");
  eventList.id = "inspectorEvents";
  eventList.className = "inspector-events";
  duration.after(eventList);
  inspector.querySelector(".actions").before(notes.closest(".field"));
  inspector.append(detectEvents);
  document.getElementById("save").textContent = "Save clip";
  document.getElementById("addTop").textContent = "+ Add clip";
  markDoneTop.textContent = "Mark done";
  player.controls = false;
  const transport = document.createElement("div");
  transport.className = "transport";
  transport.innerHTML =
    '<button id="frameBack" title="Previous source frame (Q)">◀│</button><button id="transportPlay" title="Play / pause (Space)">▶</button><button id="frameForward" title="Next source frame (W)">│▶</button><span>♫</span><input class="volume" id="transportVolume" aria-label="Preview volume" type="range" min="0" max="1" step=".05"><span id="playbackClock" class="playback-clock">0:00 / 0:00</span><button id="fullScreenPlayer" title="Fullscreen preview">⛶</button>';
  document.querySelector(".viewer").append(transport);
  document.getElementById("frameBack").onclick = () =>
    movePlayhead(-frameStep());
  document.getElementById("frameForward").onclick = () =>
    movePlayhead(frameStep());
  document.getElementById("transportPlay").onclick = manualTogglePlay;
  document.getElementById("transportVolume").oninput = (event) => {
    player.volume = Number(event.target.value);
  };
  document.getElementById("fullScreenPlayer").onclick = () =>
    document.fullscreenElement
      ? document.exitFullscreen()
      : document.querySelector(".viewer").requestFullscreen();
  document.querySelector(".timeline-head").firstElementChild.innerHTML =
    '<span id="sourceDuration">Source timeline</span>';
  const legend = document.createElement("span");
  legend.className = "event-legend";
  legend.innerHTML =
    '<span><i class="event-dot" style="background:#e77272"></i>Kill</span><span><i class="event-dot" style="background:#ac86da"></i>Headshot</span><span><i class="event-dot" style="background:#e6b65f"></i>Death</span>';
  document
    .querySelector(".timeline-head")
    .insertBefore(
      legend,
      document.querySelector(".timeline-head").lastElementChild,
    );
  const projectList = document.createElement("div");
  projectList.id = "projectList";
  projectList.className = "project-list";
  document.querySelector(".media-body").append(projectList);
  const settingsNav = document.createElement("div");
  settingsNav.id = "settingsNav";
  settingsNav.className = "settings-nav";
  document.querySelector(".media-body").append(settingsNav);
  const exportToolbar = document.createElement("div");
  exportToolbar.id = "exportToolbar";
  exportToolbar.className = "toolbar-mode";
  exportToolbar.innerHTML =
    '<button id="exportOptionsToggle" class="pane-toggle">Options</button><span class="toolbar-heading">Export <span class="workspace-subtitle" id="exportWorkspaceHeading"></span></span><button id="showAssembly" type="button">Open assembly</button><button id="prepareWorkspaceExport" class="primary">Prepare VEGAS export</button>';
  document.querySelector(".toolbar").append(exportToolbar);
  document.getElementById("exportOptionsToggle").onclick = () =>
    toggleCompactDrawer("inspector");
  document.getElementById("prepareWorkspaceExport").onclick = () =>
    exportClipsToVegas(
      [...exportSelection],
      document.getElementById("prepareWorkspaceExport"),
    );
  const exportView = document.createElement("div");
  exportView.id = "exportView";
  exportView.className = "export-view";
  exportView.innerHTML =
    '<div class="export-filters"><label>Source video<select id="exportSourceFilter"></select></label><label>Map<select id="exportMapFilter"></select></label><label>Event<select id="exportEventFilter"></select></label><label>Search<input id="exportSearch" type="search" placeholder="Name, tags…"></label><button id="selectFilteredExport">Select filtered</button><button id="clearWorkspaceExport">Clear</button></div><div class="export-table-scroll" id="exportTable"><div></div></div><div class="export-history"><h3>Export history</h3></div>';
  document.querySelector(".workarea").append(exportView);
  document
    .querySelector(".export-history")
    .append(document.getElementById("vegasExportHistory"));
  const exportOptions = document.createElement("div");
  exportOptions.id = "exportOptions";
  exportOptions.className = "export-options";
  exportOptions.append(clipExportActions);
  exportOptions.insertAdjacentHTML(
    "beforeend",
    '<div id="exportSummary" class="export-summary"></div><div id="exportPreflight" class="export-preflight" role="status">Select clips, then prepare the export. Preflight checks sources, ranges and markers before VEGAS starts.</div>',
  );
  document.querySelector(".inspector-panel").append(exportOptions);
  document.getElementById("selectFilteredExport").onclick = () => {
    filteredExportClips().forEach((clip) => exportSelection.add(clip.id));
    renderExportWorkspace();
    rememberReview();
  };
  document.getElementById("clearWorkspaceExport").onclick = () => {
    exportSelection.clear();
    renderExportWorkspace();
    rememberReview();
  };
  for (const [id, key] of [
    ["exportSourceFilter", "source"],
    ["exportMapFilter", "map"],
    ["exportEventFilter", "event"],
    ["exportSearch", "search"],
  ])
    document
      .getElementById(id)
      .addEventListener(id === "exportSearch" ? "input" : "change", (event) => {
        exportFilters[key] = event.target.value;
        document.getElementById("exportTable").scrollTop = 0;
        renderExportWorkspace();
        rememberReview();
      });
  document
    .getElementById("exportTable")
    .addEventListener("scroll", renderExportTable);
  const projectToolbar = document.getElementById("projectToolbar");
  projectToolbar.insertAdjacentHTML(
    "afterbegin",
    '<button id="projectListToggle" class="pane-toggle">Projects</button>',
  );
  document.getElementById("projectListToggle").onclick = () =>
    toggleCompactDrawer("media");
  document
    .querySelector(".project-actions")
    .insertAdjacentHTML(
      "beforeend",
      '<button id="continueReviewTop">Open review</button><button id="projectExportTop">Export selected</button><button id="projectDetailsToggle">Project settings</button>',
    );
  const projectHeader = document.createElement("div");
  projectHeader.className = "workspace-list-title";
  projectHeader.id = "projectListHeader";
  projectHeader.append(
    document.createTextNode("Projects "),
    document.getElementById("newProjectTop"),
  );
  document.getElementById("projectList").before(projectHeader);
  document
    .getElementById("projectInspector")
    .prepend(
      document.getElementById("archiveProjectTop"),
      document.getElementById("deleteProjectTop"),
    );
  document.getElementById("continueReviewTop").onclick = () =>
    setWorkspace("review");
  document.getElementById("projectExportTop").onclick = () => {
    projectItems()
      .filter((clip) => clip.status === "selected")
      .forEach((clip) => exportSelection.add(clip.id));
    setWorkspace("export");
  };
  document.getElementById("projectDetailsToggle").onclick = () => {
    app.classList.toggle("project-details-open");
    if (app.classList.contains("compact-layout"))
      toggleCompactDrawer("inspector");
  };
  document.getElementById("settingsToolbar").innerHTML =
    '<button id="settingsCategoriesToggle" class="pane-toggle">Categories</button><span class="toolbar-heading">Settings <span class="workspace-subtitle">Global preferences</span></span>';
  document.getElementById("settingsToolbar").style.removeProperty("display");
  document.getElementById("settingsCategoriesToggle").onclick = () =>
    toggleCompactDrawer("media");
  const status = document.createElement("footer");
  status.className = "app-status";
  status.innerHTML =
    '<i id="globalStatusDot" class="status-indicator"></i><span id="appMessage" role="status" aria-live="polite">Loading project…</span><span class="status-project" id="statusProject"></span><span id="statusQueue"></span><button id="statusPause">Pause</button>';
  document.body.append(status);
  document.getElementById("statusPause").onclick = toggleDetectionQueue;
  const scaleShortcut = document.createElement("div");
  scaleShortcut.className = "status-scale";
  scaleShortcut.setAttribute("aria-label", "Interface scale");
  scaleShortcut.innerHTML = '<button id="statusScaleDown" type="button" title="Decrease text size" aria-label="Decrease text size">−</button><span id="statusScaleValue">100%</span><button id="statusScaleUp" type="button" title="Increase text size" aria-label="Increase text size">+</button><button id="statusScaleReset" type="button" title="Reset text size" aria-label="Reset text size">0</button>';
  status.insertBefore(scaleShortcut, document.getElementById("statusPause"));
  document.getElementById("statusScaleDown").onclick = () => window.adjustInterfaceScale(-0.05);
  document.getElementById("statusScaleUp").onclick = () => window.adjustInterfaceScale(0.05);
  document.getElementById("statusScaleReset").onclick = () => window.adjustInterfaceScale(0);
  for (const node of [statusLine, projectStatusLine])
    new MutationObserver(() => {
      if (node.textContent) {
        desktopMessage = node.textContent;
        renderDesktopStatus();
        if (desktopWorkspace === "export")
          document.getElementById("exportPreflight").textContent =
            node.textContent;
      }
    }).observe(node, { childList: true, subtree: true, characterData: true });
  for (const [panel, variable, min, max] of [
    [document.querySelector(".media-panel"), "library", 210, 430],
    [document.querySelector(".inspector-panel"), "inspector", 250, 430],
  ]) {
    const separator = document.createElement("div");
    separator.className = "pane-resizer";
    separator.tabIndex = 0;
    separator.setAttribute("role", "separator");
    separator.setAttribute("aria-label", `Resize ${variable} pane`);
    panel.append(separator);
    let origin = null;
    separator.onpointerdown = (event) => {
      origin = { x: event.clientX, width: panel.clientWidth };
      separator.setPointerCapture(event.pointerId);
    };
    separator.onpointermove = (event) => {
      if (!origin) return;
      const scale = desktopScale();
      const width = Math.max(
        min,
        Math.min(
          max,
          (origin.width +
            (event.clientX - origin.x) * (variable === "inspector" ? -1 : 1)) /
            scale,
        ),
      );
      desktopProfile[`${variable}Width`] = width;
      document.documentElement.style.setProperty(
        `--${variable}-width`,
        `${width / 12}rem`,
      );
    };
    separator.onpointerup = () => {
      origin = null;
      storeDesktopProfile();
    };
    separator.onkeydown = (event) => {
      if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
      event.preventDefault();
      const width = Math.max(
        min,
        Math.min(
          max,
          (desktopProfile[`${variable}Width`] ||
            panel.clientWidth / desktopScale()) +
            (event.key === "ArrowRight" ? 10 : -10),
        ),
      );
      desktopProfile[`${variable}Width`] = width;
      document.documentElement.style.setProperty(
        `--${variable}-width`,
        `${width / 12}rem`,
      );
      storeDesktopProfile();
    };
  }
  let clipResize = null;
  const clipSeparator = document.querySelector(".clip-resizer");
  clipSeparator.onpointerdown = (event) => {
    clipResize = { y: event.clientY, height: reviewClips.clientHeight };
    clipSeparator.setPointerCapture(event.pointerId);
  };
  clipSeparator.onpointermove = (event) => {
    if (!clipResize) return;
    desktopProfile.clipHeight = Math.max(
      160,
      Math.min(
        innerHeight * 0.45,
        (clipResize.height + clipResize.y - event.clientY) / desktopScale(),
      ),
    );
    applyDesktopScale();
  };
  clipSeparator.onpointerup = () => {
    clipResize = null;
    storeDesktopProfile();
  };
  for (const [property, css] of [
    ["libraryWidth", "library-width"],
    ["inspectorWidth", "inspector-width"],
    ["clipHeight", "clip-pane-height"],
  ])
    if (desktopProfile[property])
      document.documentElement.style.setProperty(
        `--${css}`,
        `${desktopProfile[property] / 12}rem`,
      );
  player.addEventListener("loadedmetadata", () => {
    if (pendingSeek?.source === currentSource) {
      player.currentTime = clampTime(pendingSeek.time);
      pendingSeek = null;
    }
    renderTimeline();
  });
  let lastRemember = 0;
  player.addEventListener("timeupdate", () => {
    document.getElementById("playbackClock").textContent =
      `${formatClipTime(player.currentTime)} / ${formatClipTime(durationLimit())}`;
    if (Date.now() - lastRemember > 500) {
      rememberReview();
      lastRemember = Date.now();
    }
  });
  for (const type of ["play", "pause"])
    player.addEventListener(
      type,
      () =>
        (document.getElementById("transportPlay").textContent = player.paused
          ? "▶"
          : "❚❚"),
    );
  addEventListener("beforeunload", () => {
    rememberReview();
    if (desktopContextReady) {
      clearTimeout(desktopContextTimer);
      pushDesktopContext(true).catch(() => {});
    }
  });
  addEventListener("resize", () => {
    applyDesktopScale();
    renderClipList();
    renderVideoList();
    renderTimeline();
  });
  projectSelector.onchange = async () => {
    rememberReview();
    desktopContextReady = false;
    activeProjectId = Number(projectSelector.value);
    currentSource = "";
    activeId = null;
    exportSelection.clear();
    desktopRestoredProject = null;
    await fetch(`/api/projects/${activeProjectId}/activate`, {
      method: "POST",
    });
    await loadData();
  };
}

function eventSummary(clip) {
  const counts = new Map();
  for (const event of clip.kills || [])
    counts.set(event.type, (counts.get(event.type) || 0) + 1);
  if (!counts.size)
    for (const tag of splitTags(clip.tags).slice(0, 3)) counts.set(tag, 1);
  return [...counts]
    .map(
      ([kind, count]) =>
        `<span class="event-chip ${escapeHtml(kind)}" title="${escapeHtml(kind)}${count > 1 ? ` ×${count}` : ""}">${escapeHtml({ kill: "K", headshot: "HS", death: "D", first_blood: "FB", no_scope: "NS" }[kind] || kind)}${count > 1 ? ` ×${count}` : ""}</span>`,
    )
    .join("");
}
renderClipList = function () {
  const query = clipTableQuery.toLowerCase();
  const clips = sourceItems()
    .filter(
      (clip) =>
        !query ||
        `${clip.category} ${clip.tags} ${clip.status}`
          .toLowerCase()
          .includes(query),
    )
    .sort((a, b) => {
      const compare = ["start", "end"].includes(clipTableSort)
        ? Number(a[clipTableSort]) - Number(b[clipTableSort])
        : String(a[clipTableSort]).localeCompare(String(b[clipTableSort]));
      return clipTableDescending ? -compare : compare;
    });
  if (!clips.length) {
    clipList.innerHTML =
      '<div class="empty-state"><strong>No clips to show</strong><span>Detect events, accept a pending proposal, or add a clip at the playhead.</span></div>';
    return;
  }
  renderVirtualRows(clipList, clips, 30 * desktopScale(), (clip) => {
    const row = document.createElement("div");
    row.className = `clip-navigator-row${clip.id === activeId ? " active" : ""}`;
    row.setAttribute("role", "option");
    row.setAttribute("aria-selected", String(clip.id === activeId));
    row.innerHTML = `<button class="clip-play" data-play-clip="${clip.id}" aria-label="Play ${escapeHtml(clip.category)}">▶</button><button class="clip-navigator-select" data-select-clip="${clip.id}" title="${escapeHtml(clip.category)}">${escapeHtml(clip.category)}</button><span class="event-chips">${eventSummary(clip)}</span><span class="numeric">${formatClipTime(clip.start)}</span><span class="numeric">${formatClipTime(clip.end)}</span><span class="numeric">${(clip.end - clip.start).toFixed(1)}s</span><span><i class="pill ${statusClass(clip.status)}">${escapeHtml(clip.status)}</i></span><button class="overflow-button" data-export-clip="${clip.id}" title="Export this clip to VEGAS">⋯</button>`;
    row.querySelector("[data-select-clip]").onclick = () =>
      selectClip(clip.id, true);
    row.querySelector("[data-play-clip]").onclick = () => playClip(clip.id);
    row.querySelector("[data-export-clip]").onclick = () =>
      showClipActions(clip, row.querySelector("[data-export-clip]"));
    return row;
  });
};
renderVideoList = function () {
  document.getElementById("sourceStateFilter").hidden = mediaMode === "clips";
  document.getElementById("reviewStatusFilters").hidden = mediaMode !== "clips";
  document.getElementById("reviewClipControls").hidden = mediaMode !== "clips";
  document
    .querySelectorAll("#reviewStatusFilters button")
    .forEach((button) =>
      button.classList.toggle(
        "active",
        clipStatusFilters.has(button.dataset.filterState),
      ),
    );
  mediaModeVideos.classList.toggle("active", mediaMode === "videos");
  mediaModeClips.classList.toggle("active", mediaMode === "clips");
  renderClipExportActions();
  if (mediaMode === "clips") {
    renderLibraryClips();
    return;
  }
  const query = videoSearch.value.toLowerCase();
  const sources = projectVideos().filter(
    (video) =>
      (!query || fileName(video.source).toLowerCase().includes(query)) &&
      (sourceStateFilter === "all" ||
        (sourceStateFilter === "failed"
          ? detectionFor(video)?.state === "failed"
          : video.review_status === sourceStateFilter)),
  );
  if (!sources.length) {
    videoList.innerHTML =
      '<div class="empty-state"><strong>No videos here</strong><span>Adjust your filters or scan the project folders.</span><button id="emptyScanSources">Scan folders</button></div>';
    document.getElementById("emptyScanSources").onclick = scanProjectFolders;
    return;
  }
  renderVirtualRows(videoList, sources, 66 * desktopScale(), (video) => {
    const row = document.createElement("button");
    row.className = `video-row${video.source === currentSource ? " active" : ""}`;
    row.dataset.videoId = String(video.id);
    const detection = detectionFor(video),
      label = detectionLabel(detection);
    row.innerHTML = `<img class="source-thumb" loading="lazy" src="/api/videos/${video.id}/thumbnail?time=${Math.min(2, video.duration / 10)}" alt=""><span class="source-copy"><span class="row-title" title="${escapeHtml(fileName(video.source))}">${escapeHtml(fileName(video.source))}</span><span class="row-meta"><span>${video.clip_count} clips · ${formatShortTime(video.duration)}</span><i class="pill ${video.review_status === "done" ? "done" : ""}">${reviewStatusLabel(video.review_status)}</i></span>${detection && ["queued", "detecting", "failed", "proposal_ready"].includes(detection.state) ? `<span class="row-meta" title="${escapeHtml(detection.error || label)}">${escapeHtml(label)}${["queued", "detecting"].includes(detection.state) ? ` <span data-cancel-detection="${video.id}" title="Cancel detection">×</span>` : ""}</span>` : ""}${video.missing ? `<span class="video-relink" tabindex="0" role="button" data-relink-video="${video.id}">Source missing · Relink</span>` : ""}</span>`;
    row.querySelector("img").onerror = (event) => {
      event.target.removeAttribute("src");
      event.target.classList.add("unavailable");
    };
    row.onclick = () => selectVideo(video.source);
    const cancel = row.querySelector("[data-cancel-detection]");
    if (cancel)
      cancel.onclick = (event) => {
        event.stopPropagation();
        cancelDetection(video.id);
      };
    const relink = row.querySelector("[data-relink-video]");
    if (relink) {
      relink.onclick = (event) => {
        event.stopPropagation();
        relinkVideo(video.id, relink);
      };
      relink.onkeydown = (event) => {
        if (["Enter", " "].includes(event.key)) {
          event.preventDefault();
          event.stopPropagation();
          relinkVideo(video.id, relink);
        }
      };
    }
    return row;
  });
};
let reviewSelectionAnchor = null;
function filteredReviewClips() {
  const terms = videoSearch.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const tag = document.getElementById("reviewTagFilter").value;
  return projectItems().filter(clip => {
    if (!clipStatusFilters.has(clip.status) && !(clipStatusFilters.has("used") && clip.export_count > 0)) return false;
    const searchable = `${clip.category || ""} ${clip.tags || ""} ${fileName(clip.source)}`.toLowerCase();
    return terms.every(term => searchable.includes(term))
      && (!tag || splitTags(clip.tags).some(value => value.toLowerCase() === tag));
  });
}
function selectReviewClip(clip, extend, clips) {
  const from = extend ? clips.findIndex(item => item.id === reviewSelectionAnchor) : -1;
  if (from >= 0) {
    const to = clips.findIndex(item => item.id === clip.id);
    clips.slice(Math.min(from, to), Math.max(from, to) + 1).forEach(item => exportSelection.add(item.id));
    renderVideoList();
  } else {
    reviewSelectionAnchor = clip.id;
    toggleExportSelection(clip.id);
  }
}
renderLibraryClips = function () {
  const filter = document.getElementById("reviewTagFilter");
  const tagOptions = new Map(projectItems().flatMap(clip => splitTags(clip.tags).map(tag => [tag.toLowerCase(), tag])));
  const options = [...tagOptions].sort((left, right) => left[1].localeCompare(right[1]));
  const tag = filter.value;
  const optionMarkup = '<option value="">All tags</option>' + options.map(([key, label]) =>
    `<option value="${escapeHtml(key)}">${escapeHtml(label)}</option>`).join("");
  if (filter.dataset.options !== optionMarkup) {
    filter.innerHTML = optionMarkup;
    filter.dataset.options = optionMarkup;
    filter.value = tagOptions.has(tag) ? tag : "";
  }
  const clips = filteredReviewClips();
  document.getElementById("selectFilteredReviewClips").disabled = !clips.some(clip => !exportSelection.has(clip.id));
  document.getElementById("clearReviewClipSelection").disabled = exportSelection.size === 0;
  document.getElementById("reviewClipSelectionCount").textContent = `${exportSelection.size} selected`;
  if (!clips.length) {
    videoList.innerHTML =
      '<div class="empty-state">No clips match this view.</div>';
    return;
  }
  renderVirtualRows(videoList, clips, 82 * desktopScale(), (clip) => {
    const row = document.createElement("button");
    row.className = `clip-row${activeId === clip.id ? " active" : ""}`;
    row.classList.add("clip-library-row");
    const video = videos.find(video => video.source === clip.source);
    const previewTime = clip.kills?.[0]?.time ?? clip.start;
    row.innerHTML = `<img class="source-thumb" loading="lazy" src="/api/videos/${video?.id}/thumbnail?time=${previewTime}" alt="Clip preview"><span class="source-copy"><span class="row-title" title="${escapeHtml(clip.category)}">${escapeHtml(clip.category)}</span><span class="row-meta">${formatClipTime(clip.start)} · ${(clip.end-clip.start).toFixed(1)}s <i class="pill ${statusClass(clip.status)}">${escapeHtml(clip.status)}</i>${exportSelection.has(clip.id) ? " ✓" : ""}</span><span class="event-chips">${eventSummary(clip)}</span><span class="row-meta clip-properties" title="${escapeHtml(clip.tags || '')}">${escapeHtml(clip.tags || '')}</span></span>`;
    row.querySelector("img").onerror = event => { event.target.removeAttribute("src"); event.target.classList.add("unavailable"); };
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.className = "review-clip-checkbox";
    checkbox.checked = exportSelection.has(clip.id);
    checkbox.setAttribute("aria-label", `Select clip ${clip.category}`);
    checkbox.onclick = (event) => {
      event.stopPropagation();
      selectReviewClip(clip, event.shiftKey, clips);
    };
    row.prepend(checkbox);
    row.onclick = (event) => {
      if (event.ctrlKey || event.metaKey || event.shiftKey) selectReviewClip(clip, event.shiftKey, clips);
      else selectClipFromLibrary(clip.id);
    };
    return row;
  });
};
renderVideoMatchPanel = function () {
  desktopBase.renderVideoMatchPanel();
  const panel = document.getElementById("videoMatchPanel"),
    video = currentVideo();
  if (!video || !matchAnalysisEnabled()) return;
  const select = panel.querySelector("select"),
    saveButton = panel.querySelector("#saveVideoMatch"),
    match = video.match_snapshot || {};
  panel.replaceChildren();
  const summary = document.createElement("div");
  summary.className = "match-line";
  summary.innerHTML = `<span>Match <strong>${video.match_id ? `${escapeHtml(match.map)} · ${escapeHtml(match.game)} · ${escapeHtml(match.result)}` : "Not associated"}</strong></span><button id="changeVideoMatch">Change</button>`;
  panel.append(summary);
  const provenance = document.createElement("span");
  provenance.className = "panel-subtitle";
  provenance.textContent = `Recording: ${video.recording_time_utc ? new Date(video.recording_time_utc).toLocaleString() : "Time unavailable"} · ${video.recording_time_source || "unknown"}${(video.match_candidates || []).length > 1 ? " · ambiguous" : ""}`;
  panel.append(provenance);
  const matchInterval = candidate => {
    if (!candidate) return '';
    const end = new Date(candidate?.ended_at);
    const duration = Number(candidate?.duration_seconds);
    if (!candidate?.ended_at || !Number.isFinite(end.getTime())) return 'Match time unavailable';
    if (candidate.duration_seconds == null || !Number.isFinite(duration) || duration < 0) return `Match ended ${end.toLocaleString()} · duration unknown`;
    const start = new Date(end.getTime() - duration * 1000);
    return `Match (local): ${start.toLocaleString()} → ${end.toLocaleString()}`;
  };
  if (video.match_id) {
    const interval = document.createElement('span'); interval.className='panel-subtitle'; interval.textContent=matchInterval(match); panel.append(interval);
  }
  const choices = document.createElement("div");
  choices.className = "match-choices";
  choices.hidden = !matchExpanded;
  if (select) choices.append(select);
  if (saveButton) choices.append(saveButton);
  if (select) {
    const interval = document.createElement('span'); interval.className='panel-subtitle';
    const updateInterval = () => interval.textContent=matchInterval(matchArchive.find(candidate => candidate.match_id === select.value));
    select.addEventListener('change', updateInterval); updateInterval(); choices.append(interval);
  }
  panel.append(choices);
  summary.querySelector("button").onclick = () => {
    matchExpanded = !matchExpanded;
    choices.hidden = !matchExpanded;
  };
};
renderEditor = function () {
  const focused =
    document.getElementById("clipInspector").contains(document.activeElement) &&
    ["INPUT", "TEXTAREA"].includes(document.activeElement.tagName)
      ? document.activeElement
      : null;
  const unsaved = focused?.value;
  desktopBase.renderEditor();
  if (focused) focused.value = unsaved;
  const video = currentVideo(),
    clip = activeItem();
  document.getElementById("sourceDuration").textContent =
    `Source duration ${formatClipTime(video?.duration || 0)}`;
  document.getElementById("inspectorDuration").textContent =
    `Duration ${Math.max(0, Number(end.value) - Number(start.value)).toFixed(2)} seconds`;
  document.getElementById("transportVolume").value = String(player.volume);
  document.getElementById("inspectorEvents").innerHTML = (clip?.kills || [])
    .map(
      (event) =>
        `<button class="event-occurrence" data-event-time="${Number(event.time)}">${formatClipTime(event.time)} · ${escapeHtml(event.type)}</button>`,
    )
    .join("");
  document.querySelectorAll("[data-event-time]").forEach(
    (button) =>
      (button.onclick = () => {
        player.currentTime = Number(button.dataset.eventTime);
        renderTimeline();
      }),
  );
  if (video)
    markDoneTop.textContent =
      video.review_status === "done" ? "UnDONE" : "Mark done";
};
renderTimeline = function () {
  desktopBase.renderTimeline();
  trim.classList.toggle("has-active-clip", !!activeItem());
  const video = currentVideo();
  trim.querySelectorAll(".event-marker").forEach((node) => node.remove());
  if (video?.id !== timelineSource) {
    timelineSource = video?.id;
    timelineEvents = [];
    trim.querySelector(".frame-strip")?.remove();
    if (video) {
      const strip = document.createElement("div");
      strip.className = "frame-strip";
      strip.innerHTML = Array.from(
        { length: 10 },
        (_, i) =>
          `<img loading="lazy" src="/api/videos/${video.id}/thumbnail?time=${(((video.duration - 0.1) * i) / 10).toFixed(3)}" alt="">`,
      ).join("");
      trim.prepend(strip);
      strip
        .querySelectorAll("img")
        .forEach((img) => (img.onerror = () => img.removeAttribute("src")));
      fetch(`/api/videos/${video.id}/events`)
        .then((response) => (response.ok ? response.json() : []))
        .then((events) => {
          if (currentVideo()?.id === video.id) {
            timelineEvents = events;
            renderTimeline();
          }
        })
        .catch(() => {});
    }
  }
  const occurrences = timelineEvents.length
    ? timelineEvents
    : sourceItems().flatMap((clip) =>
        (clip.kills || []).map((event) => ({
          timestamp: event.time,
          event_type: event.type,
        })),
      );
  const sameTimeCounts = new Map();
  const renderedEvents = new Set();
  for (const event of occurrences) {
    const timeKey = Number(event.timestamp).toFixed(3);
    const eventKey = `${timeKey}:${event.event_type}`;
    if (renderedEvents.has(eventKey)) continue;
    renderedEvents.add(eventKey);
    const marker = document.createElement("button");
    marker.className = "event-marker";
    marker.dataset.eventTime = event.timestamp; marker.dataset.eventType = event.event_type;
    marker.style.left = percent(Number(event.timestamp));
    const offset = sameTimeCounts.get(timeKey) || 0;
    sameTimeCounts.set(timeKey, offset + 1);
    marker.style.transform = `translateX(${offset * 3}px)`;
    marker.style.setProperty(
      "--event-color",
      event.event_type === "death"
        ? "#e6b65f"
        : event.event_type === "headshot"
          ? "#ac86da"
          : "#e77272",
    );
    marker.title = `${event.event_type} · ${formatClipTime(event.timestamp)}`;
    marker.setAttribute("aria-label", marker.title);
    marker.onpointerdown = (e) => e.stopPropagation();
    marker.onclick = () => {
      player.currentTime = Number(event.timestamp);
      renderTimeline();
    };
    trim.insertBefore(marker, playhead);
  }
};
selectVideo = function (source) {
  rememberReview();
  desktopBase.selectVideo(source);
  const context =
    desktopProfile.projects[String(activeProjectId)]?.videos?.[source];
  if (context) {
    const clip = sourceItems().find((item) => item.id === context.clipId);
    activeId = clip?.id ?? sourceItems()[0]?.id ?? null;
    workStart = Number(clip?.start || 0);
    workEnd = Number(clip?.end || currentVideo()?.duration || 1);
    pendingSeek = { source, time: context.time || 0 };
    if (
      player.readyState >= 1 &&
      player.src.includes(`/media/video/${currentVideo()?.id}`)
    ) {
      player.currentTime = clampTime(context.time);
      pendingSeek = null;
    }
    render();
  }
  matchExpanded = false;
  rememberReview();
};
selectClip = function (id, seek = false) {
  rememberReview();
  desktopBase.selectClip(id, seek);
  if (seek) pendingSeek = null;
  refreshProposal(currentVideo()?.id);
  rememberReview();
};

function sourceIsInFolder(source, folder) {
  const normalize = (value) =>
    String(value).replace(/\\/g, "/").replace(/\/+$/g, "").toLowerCase();
  return normalize(source).startsWith(normalize(folder) + "/");
}
function renderDesktopStatus() {
  const failed = Object.values(detectionStates).filter(
    (detection) => detection.state === "failed",
  ).length;
  const busy = detectionQueue.active + detectionQueue.queued;
  document.getElementById("appMessage").textContent = desktopMessage;
  document.getElementById("globalStatusDot").className =
    `status-indicator${failed ? " error" : busy ? " busy" : ""}`;
  document.getElementById("statusProject").textContent =
    `${activeProject()?.name || "Project"} · ${projectVideos().length} videos · ${projectItems().length} clips`;
  document.getElementById("statusQueue").textContent = failed
    ? `${failed} detection error(s)`
    : busy
      ? `${detectionQueue.active} detecting · ${detectionQueue.queued} queued`
      : "Detection idle";
  const pause = document.getElementById("statusPause");
  pause.textContent = detectionQueue.paused ? "Resume" : "Pause";
  pause.disabled = !busy && !detectionQueue.paused;
  renderDetectionManager();
}
renderProjectView = function () {
  const project = activeProject();
  if (!project) return;
  const sources = projectVideos(),
    clips = projectItems(),
    selected = clips.filter((clip) => clip.status === "selected"),
    done = sources.filter((video) => video.review_status === "done").length;
  projectToolbarTitle.textContent = project.name;
  document.getElementById("projectList").innerHTML = projects
    .map(
      (item) =>
        `<button data-project-id="${item.id}" class="${item.id === project.id ? "active" : ""}"><strong>${escapeHtml(item.name)}</strong><span class="panel-subtitle">${item.video_count || 0} videos · ${item.clip_count || 0} clips</span></button>`,
    )
    .join("");
  document.querySelectorAll("[data-project-id]").forEach(
    (button) =>
      (button.onclick = () => {
        projectSelector.value = button.dataset.projectId;
        projectSelector.onchange();
      }),
  );
  const folders = String(project.input_dir || "")
    .split(/\r?\n/)
    .filter(Boolean);
  projectView.innerHTML = `<div class="project-hero"><h2>${escapeHtml(project.name)}</h2><span class="panel-subtitle">Project overview · sources, review and final renders</span></div><div class="dashboard-stats">${[
    [sources.length, "videos"],
    [clips.length, "clips"],
    [sources.length - done, "to review"],
    [selected.length, "selected"],
    [done, "done"],
  ]
    .map(
      ([count, label]) =>
        `<div class="dashboard-stat"><strong>${count}</strong><span>${label}</span></div>`,
    )
    .join(
      "",
    )}</div><div class="dashboard-grid"><section class="dashboard-panel"><h3>Source folders <button id="dashboardAddFolder">+ Add folder</button></h3><table class="desktop-table"><thead><tr><th>Path</th><th>Indexed videos</th></tr></thead><tbody>${folders.map((folder) => `<tr><td><span title="${escapeHtml(folder)}">${escapeHtml(folder.split(/[\\/]/).filter(Boolean).slice(-2).join(" / "))}</span></td><td class="numeric">${sources.filter((video) => sourceIsInFolder(video.source, folder)).length}</td></tr>`).join("") || '<tr><td colspan="2">Add a source folder in Project settings, then scan.</td></tr>'}</tbody></table></section><section class="dashboard-panel"><h3>Review progress</h3><div class="content"><table class="desktop-table progress-table">${[
    ["new", "NEW"],
    ["in_progress", "DRAFT"],
    ["done", "DONE"],
  ]
    .map(
      ([state, label]) =>
        `<tr><td><i class="pill ${state === "done" ? "done" : ""}">${label}</i></td><td>${sources.filter((video) => video.review_status === state).length}</td></tr>`,
    )
    .join(
      "",
    )}</table><button id="dashboardContinue" class="primary continue-review">▶ Continue review · ${sources.length - done} to review</button></div></section><section class="dashboard-panel"><h3>Final renders <button id="refreshFinalRenders">Refresh</button></h3><table class="desktop-table"><thead><tr><th>Preview</th><th>File</th><th>Duration</th><th>State</th><th>Actions</th></tr></thead><tbody>${finalRenders.map((render) => `<tr data-final-render-id="${render.id}"><td><img class="render-thumb" loading="lazy" src="/final-renders/${render.id}/thumbnail" alt="Render preview"></td><td>${escapeHtml(fileName(render.path))}</td><td class="numeric">${formatClipTime(render.duration)}</td><td>${escapeHtml(render.state)}</td><td class="actions-cell">${["candidate", "confirmed"].includes(render.state) ? `<button data-play-render="${render.id}">▶ Play</button> ` : ""}${render.state === "candidate" ? `<button data-confirm-render="${render.id}" class="primary">Confirm</button> <button data-reject-render="${render.id}">Reject</button>` : render.state === "confirmed" ? `<button data-reject-render="${render.id}">Unmark</button>` : ""}</td></tr><tr id="renderPlayback${render.id}" hidden><td colspan="5"></td></tr>`).join("") || '<tr><td colspan="5">No final renders. Link a VEGAS project or render folder in Project settings.</td></tr>'}</tbody></table></section><section class="dashboard-panel"><h3>Recent activity</h3>${
    activityLogs
      .slice(-8)
      .reverse()
      .map(
        (log) =>
          `<div class="activity-row"><time>${escapeHtml(log.created_at)}</time>${escapeHtml(log.message)}</div>`,
      )
      .join("") || '<div class="empty-state">No activity yet.</div>'
  }</section></div>`;
  document.getElementById("dashboardContinue").onclick = () =>
    setWorkspace("review");
  document.getElementById("dashboardAddFolder").onclick = () => {
    app.classList.add("project-details-open");
    if (app.classList.contains("compact-layout"))
      toggleCompactDrawer("inspector");
    browseFolder("projectInputFolders", true);
  };
  document.getElementById("refreshFinalRenders").onclick =
    refreshFinalRenderList;
  projectView
    .querySelectorAll("[data-confirm-render],[data-reject-render]")
    .forEach(
      (button) =>
        (button.onclick = () =>
          changeFinalRenderState(
            button.dataset.confirmRender || button.dataset.rejectRender,
            button.hasAttribute("data-confirm-render")
              ? "confirmed"
              : "rejected",
          )),
    );
  projectView.querySelectorAll("[data-play-render]").forEach(
    (button) =>
      (button.onclick = () => {
        const row = document.getElementById(
          `renderPlayback${button.dataset.playRender}`,
        );
        row.hidden = !row.hidden;
        if (!row.hidden) {
          row.firstElementChild.innerHTML = `<video class="render-preview" controls autoplay src="/final-renders/${button.dataset.playRender}/media"></video>`;
          row.querySelector("video").volume = Number(
            appSettings.preview_volume ?? 1,
          );
        } else row.firstElementChild.replaceChildren();
      }),
  );
};

function addMcpSettings() {
  const desktop = window.precutToolDesktop;
  if (!desktop?.mcpState) return;
  const section = document.createElement("section");
  section.className = "settings-section";
  section.dataset.category = "mcp";
  section.innerHTML = `
    <h3>AI &amp; MCP Integration</h3>
    <p class="panel-subtitle">Accept connections from local MCP clients. Disabled by default.</p>
    <label class="settings-row"><input type="checkbox" id="mcpEnabled"> Enable local MCP</label>
    <label class="settings-row"><input type="checkbox" id="mcpEditor"> Allow clip trimming and detection queue control</label>
    <label class="settings-row"><input type="checkbox" id="mcpPreview"> Allow image access to registered video sources</label>
    <label class="settings-row"><input type="checkbox" id="mcpDeveloper"> Allow access to processing diagnostics</label>
    <div class="actions">
      <button type="button" id="saveMcp" disabled>Save MCP preferences</button>
      <button type="button" id="rotateMcp" disabled>Rotate token</button>
      <button type="button" id="copyMcp" disabled>Copy connection with token</button>
    </div>
    <p role="status" id="mcpStatus">Reading local MCP state…</p>`;
  settingsView.querySelector(".settings-section")?.before(section);
  const el = (id) => section.querySelector("#" + id);
  const inputs = ["mcpEnabled", "mcpEditor", "mcpPreview", "mcpDeveloper"].map(el);
  function paint(state) {
    inputs.forEach((input, index) => {
      input.checked = [state.enabled, state.editor, state.preview, state.developer][index];
      input.disabled = state.externallyConfigured;
    });
    el("saveMcp").disabled = state.externallyConfigured;
    el("rotateMcp").disabled = state.externallyConfigured || !state.enabled;
    el("copyMcp").disabled = !state.running || state.pending;
    el("mcpStatus").textContent = state.pending
      ? "Restart PrecutTool to apply the change."
      : state.problem && state.enabled ? "MCP could not load its credential. Rotate the token and restart."
        : state.running ? "Running at " + state.endpoint : "Local MCP is disabled.";
  }
  const fail = (error) => { el("mcpStatus").textContent = error.message; };
  async function save(rotate) {
    try {
      const [enabled, editor, preview, developer] = inputs.map(input => input.checked);
      paint(await desktop.saveMcpPreferences({ enabled, editor, preview, developer, rotate }));
    } catch (error) { fail(error); }
  }
  el("saveMcp").onclick = () => save(false);
  el("rotateMcp").onclick = () => save(true);
  el("copyMcp").onclick = async () => {
    try {
      await desktop.copyMcpConnection();
      el("mcpStatus").textContent = "Connection copied. It includes the private MCP token.";
    } catch (error) { fail(error); }
  };
  desktop.mcpState().then(paint, fail);
}

const settingsCategories = [
  ["scan", "Scan & detection"],
  ["processing", "Performance"],
  ["matches", "BlockFront matches"],
  ["naming", "Clip naming"],
  ["vegas", "VEGAS"],
  ["appearance", "Playback & appearance"],
  ["safety", "Backups & diagnostics"],
  ["shortcuts", "Keyboard shortcuts"],
  ...(window.precutToolDesktop?.mcpState ? [["mcp", "AI & MCP Integration"]] : []),
];
renderSettingsView = function () {
  if (desktopWorkspace !== "settings" || !projects.length || !activeProjectId)
    return;
  if (!settingsView.dataset.built) {
    document.activeElement?.blur();
    settingsView.replaceChildren();
    desktopBase.renderSettingsView();
    if (!settingsView.querySelector("#saveGlobalSettings")) return;
    settingsView.dataset.built = "1";
    settingsView.querySelectorAll(".settings-section").forEach((section) => {
      const title = section.querySelector("h3")?.textContent || "";
      section.dataset.category = title === "Processing acceleration" ? "processing" : title.includes("BlockFront")
        ? "matches"
        : title.includes("title pattern")
          ? "naming"
          : title.includes("VEGAS")
            ? "vegas"
            : title.includes("Playback")
              ? "appearance"
              : title.includes("Keyboard")
                ? "shortcuts"
                : title.includes("Diagnostics") || title.includes("licenses")
                  ? "safety"
                  : "scan";
    });
    addMcpSettings();
    const tokens = document.createElement("div");
    tokens.className = "naming-tokens";
    tokens.innerHTML = [
      "map",
      "game",
      "event_type",
      "event_tags",
      "date",
      "time",
      "result",
      "video",
      "clip_number",
    ]
      .map(
        (token) => `<button data-naming-token="${token}">{${token}}</button>`,
      )
      .join("");
    document
      .getElementById("settingClipNamePattern")
      .closest(".field")
      .after(tokens);
    tokens.querySelectorAll("button").forEach(
      (button) =>
        (button.onclick = () => {
          const input = document.getElementById("settingClipNamePattern");
          input.setRangeText(
            `{${button.dataset.namingToken}}`,
            input.selectionStart ?? input.value.length,
            input.selectionEnd ?? input.value.length,
            "end",
          );
          input.focus();
          updateClipNamePatternPreview();
        }),
    );
    const revert = document.createElement("button");
    revert.textContent = "Revert";
    revert.id = "revertGlobalSettings";
    document.getElementById("saveGlobalSettings").before(revert);
    revert.parentElement.prepend(document.getElementById("settingsStatus"));
    revert.onclick = () => {
      document.activeElement?.blur();
      settingsView.dataset.built = "";
      desktopPreviewScale = null;
      applyDesktopScale();
      renderSettingsView();
    };
    document
      .getElementById("settingUiScale")
      .addEventListener("input", (event) => {
        const value = Number(event.target.value);
        if (value >= 0.8 && value <= 1.5) {
          desktopPreviewScale = value;
          applyDesktopScale();
        }
      });
  }
  if (settingsCategory === "processing") {
    const adapters = settingsView.querySelector("#processingAdapterInventory");
    const status = settingsView.querySelector("#processingBenchmarkStatus");
    if (adapters && status) fetch("/api/processing/status").then(r => {
      if (!r.ok) throw new Error("Processing status is unavailable.");
      return r.json();
    }).then(data => {
      adapters.textContent = data.display_adapters.length
        ? data.display_adapters.map(item => item.name + " (" + item.driver + ")").join(" · ")
        : "No graphics driver information was found.";
      status.textContent = data.reason;
    }).catch(error => { status.textContent = error.message; });
  }
  settingsView.querySelectorAll('[data-naming-token="map"], [data-naming-token="game"], [data-naming-token="result"]').forEach(button => { button.hidden = !matchAnalysisEnabled(); });
  document.getElementById("settingsNav").innerHTML = settingsCategories
    .map(
      ([key, label]) =>
        `<button data-settings-category="${key}" class="${settingsCategory === key ? "active" : ""}">${label}</button>`,
    )
    .join("");
  document.querySelectorAll("[data-settings-category]").forEach(
    (button) =>
      (button.onclick = () => {
        settingsCategory = button.dataset.settingsCategory;
        renderSettingsView();
        storeDesktopProfile();
      }),
  );
  settingsView.querySelector("h2").textContent =
    settingsCategories.find(([key]) => key === settingsCategory)?.[1] ||
    "Settings";
  settingsView
    .querySelectorAll("[data-category]")
    .forEach((section) =>
      section.classList.toggle(
        "category-hidden",
        section.dataset.category !== settingsCategory,
      ),
    );
};
function filteredExportClips() {
  return projectItems().filter((clip) => {
    if (clip.status === "rejected") return false;
    const source = videos.find((video) => video.source === clip.source),
      map = source?.match_snapshot?.map || "";
    return (
      (clipStatusFilters.has(clip.status) || (clipStatusFilters.has("used") && clip.export_count > 0)) &&
      (!exportFilters.source || clip.source === exportFilters.source) &&
      (!matchAnalysisEnabled() || !exportFilters.map || map === exportFilters.map) &&
      (!exportFilters.event ||
        (clip.kills || []).some(
          (event) => event.type === exportFilters.event,
        ) ||
        splitTags(clip.tags).includes(exportFilters.event)) &&
      (!exportFilters.search ||
        `${clip.category} ${clip.tags} ${fileName(clip.source)}`
          .toLowerCase()
          .includes(exportFilters.search.toLowerCase()))
    );
  });
}
function renderExportTable() {
  const table = document.getElementById("exportTable"),
    clips = filteredExportClips();
  const header = document.createElement("div");
  header.className = "export-header";
  const showMap = matchAnalysisEnabled();
  table.classList.toggle("match-disabled", !showMap);
  header.innerHTML =
    `<span></span><span>Preview</span><span>Name / tags</span><span>Source video</span>${showMap ? "<span>Map</span>" : ""}<span>Events</span><span>Source range</span><span>Duration</span><span>State</span><span></span>`;
  if (!clips.length) {
    table.replaceChildren(header);
    table.insertAdjacentHTML(
      "beforeend",
      '<div class="empty-state"><strong>No clips match these filters</strong><span>Review a video and select clips, or widen the filters.</span></div>',
    );
    return;
  }
  renderVirtualRows(
    table,
    clips,
    48 * desktopScale(),
    (clip) => {
      const row = document.createElement("div");
      row.className = `export-row${exportSelection.has(clip.id) ? " marked" : ""}`;
      const source = videos.find((video) => video.source === clip.source);
      row.innerHTML = `<input type="checkbox" aria-label="Export ${escapeHtml(clip.category)}" ${exportSelection.has(clip.id) ? "checked" : ""}><img class="export-clip-thumb" loading="lazy" src="/api/videos/${source?.id}/thumbnail?time=${clip.kills?.[0]?.time??clip.start}" alt="Clip preview"><span title="${escapeHtml(clip.category)}"><span>${escapeHtml(clip.category)}</span><small class="export-tags" title="${escapeHtml(clip.tags||'')}">${escapeHtml(clip.tags||'')}</small></span><span title="${escapeHtml(fileName(clip.source))}">${escapeHtml(fileName(clip.source))}</span>${showMap ? `<span>${escapeHtml(source?.match_snapshot?.map || "—")}</span>` : ""}<span class="event-chips">${eventSummary(clip)}</span><span class="numeric">${formatClipTime(clip.start)} – ${formatClipTime(clip.end)}</span><span class="numeric">${(clip.end - clip.start).toFixed(1)}s</span><span class="pill ${statusClass(clip.status)}">${escapeHtml(clip.status)}</span><button title="Review this clip">↗</button>`;
      row.querySelector('img').onerror=event=>{event.target.removeAttribute('src');};
      row.querySelector("input").onchange = () => {
        if (exportSelection.has(clip.id)) exportSelection.delete(clip.id);
        else exportSelection.add(clip.id);
        renderExportWorkspace();
        rememberReview();
      };
      row.querySelector("button").onclick = () => selectClip(clip.id, true);
      return row;
    },
    header,
  );
}
function renderExportWorkspace() {
  if (desktopWorkspace !== "export") return;
  document.getElementById("exportMapFilter").closest("label").hidden = !matchAnalysisEnabled();
  for (const [id, values, chosen, label] of [
    [
      "exportSourceFilter",
      projectVideos().map((video) => [video.source, fileName(video.source)]),
      exportFilters.source,
      "All videos",
    ],
    [
      "exportMapFilter",
      [
        ...new Set(
          projectVideos()
            .map((video) => video.match_snapshot?.map)
            .filter(Boolean),
        ),
      ].map((map) => [map, map]),
      exportFilters.map,
      "All maps",
    ],
    [
      "exportEventFilter",
      [
        ...new Set(
          projectItems().flatMap((clip) =>
            (clip.kills || []).map((event) => event.type),
          ),
        ),
      ].map((event) => [event, event]),
      exportFilters.event,
      "All events",
    ],
  ]) {
    const select = document.getElementById(id);
    select.innerHTML =
      `<option value="">${label}</option>` +
      values
        .map(
          ([value, text]) =>
            `<option value="${escapeHtml(value)}">${escapeHtml(text)}</option>`,
        )
        .join("");
    select.value = chosen;
  }
  document.getElementById("exportSearch").value = exportFilters.search;
  renderExportTable();
  renderClipExportActions();
  const selected = projectItems().filter((clip) =>
      exportSelection.has(clip.id),
    ),
    duration = selected.reduce(
      (total, clip) => total + Number(clip.end) - Number(clip.start),
      0,
    ),
    missing = selected.filter(
      (clip) => videos.find((video) => video.source === clip.source)?.missing,
    ).length;
  const settings = batchVegasSettings(),
    fps =
      settings.vegas_fps ||
      activeProject()?.settings?.vegas_fps ||
      appSettings.vegas_fps ||
      60;
  const sourceRates = [
    ...new Set(
      selected
        .map((clip) =>
          Number(
            videos.find((video) => video.source === clip.source)?.fps || 0,
          ),
        )
        .filter(Boolean),
    ),
  ].sort((a, b) => b - a);
  const rateSummary = sourceRates
    .map((sourceFps) =>
      appSettings.slow_motion_high_fps !== false && sourceFps > fps
        ? `${sourceFps} → ${fps} FPS · ${(fps / sourceFps).toFixed(2)}×`
        : `${sourceFps} FPS source · 1×`,
    )
    .join("<br>");
  document.getElementById("exportWorkspaceHeading").textContent =
    `${activeProject()?.name || ""} · ${selected.length} marked · ${formatClipTime(duration)} source`;
  document.getElementById("exportSummary").innerHTML =
    `<strong>${selected.length} clips marked</strong><br>${formatClipTime(duration)} source duration<br>${missing ? `${missing} missing source(s) — relink before export` : "Sources available"}<br>${selected.filter((clip) => clip.status === "used").length} previously used<br>${settings.vegas_width || activeProject()?.settings?.vegas_width || appSettings.vegas_width || 1080} × ${settings.vegas_height || activeProject()?.settings?.vegas_height || appSettings.vegas_height || 1920} canvas<br>${fps} FPS project<br>${rateSummary}<br><span class="panel-subtitle">Individual event markers are retained. Used changes only after a verified saved VEGAS project.</span>`;
  document.getElementById("prepareWorkspaceExport").disabled = !selected.length;
}
renderClipExportActions = function () {
  desktopBase.renderClipExportActions();
  clipExportActions.hidden = desktopWorkspace !== "export";
  if (desktopWorkspace === "export") {
    const overrides = activeProject()?.settings || {};
    for (const [id, key] of [
      ["batchVegasWidth", "vegas_width"],
      ["batchVegasHeight", "vegas_height"],
      ["batchVegasFps", "vegas_fps"],
    ])
      document.getElementById(id).placeholder = String(
        overrides[key] ?? appSettings[key],
      );
    for (const button of clipStatusFiltersElement.querySelectorAll(
      "[data-clip-status-filter]",
    ))
      button.classList.toggle(
        "active",
        clipStatusFilters.has(button.dataset.clipStatusFilter),
      );
    exportSelectionCount.textContent = `${exportSelection.size} marked for VEGAS`;
    clearExportSelection.disabled = !exportSelection.size;
    exportMarkedClipsButton.disabled = !exportSelection.size;
  }
};
const originalToggleExportSelection = toggleExportSelection;
toggleExportSelection = function (id) {
  originalToggleExportSelection(id);
  renderExportWorkspace();
  rememberReview();
};
const originalToggleClipStatusFilter = toggleClipStatusFilter;
toggleClipStatusFilter = function (status) {
  originalToggleClipStatusFilter(status);
  renderExportWorkspace();
  rememberReview();
};
clearMarkedClips = function () {
  exportSelection.clear();
  renderVideoList();
  renderExportWorkspace();
  rememberReview();
};
const originalMoveListFocus = moveVirtualListFocus;
moveVirtualListFocus = function (container, height, direction, callback) {
  const scaled =
    (container === clipList ? 30 : mediaMode === "videos" ? 66 : 82) *
    desktopScale();
  originalMoveListFocus(container, scaled, direction, callback);
  if (container === clipList) {
    const focused = container
      .querySelector(":focus")
      ?.closest("[data-virtual-index]");
    const id = Number(
      focused?.querySelector("[data-select-clip]")?.dataset.selectClip,
    );
    if (id) {
      selectClip(id, true);
      container.querySelector(`[data-select-clip="${id}"]`)?.focus();
    }
  }
};
render = function () {
  applyDesktopScale();
  desktopBase.render();
  renderExportWorkspace();
  renderDesktopStatus();
  syncRailButtons();
};
loadData = async function (preserveReview = false) {
  try {
    await desktopBase.loadData(preserveReview === true);
  } catch (error) {
    desktopMessage = "Could not load the project. Retry or check Diagnostics.";
    renderDesktopStatus();
    videoList.innerHTML =
      '<div class="empty-state"><strong>Project unavailable</strong><button id="retryLoadProject">Retry</button></div>';
    document.getElementById("retryLoadProject").onclick = loadData;
    return;
  }
  if (desktopRestoredProject !== activeProjectId) {
    desktopRestoredProject = activeProjectId;
    restoreReviewContext();
  }
  desktopContextReady = true;
  const refreshedVideo = currentVideo();
  if (refreshedVideo) {
    try {
      const response = await fetch(`/api/videos/${refreshedVideo.id}/events`);
      if (response.ok) {
        const refreshedEvents = await response.json();
        if (currentVideo()?.id === refreshedVideo.id)
          timelineEvents = refreshedEvents;
      }
    } catch {}
  }
  if (preserveReview === true) renderKeepingClipFields();
  else render();
};
refreshDetectionQueueStatus = async function () {
  await desktopBase.refreshDetectionQueueStatus();
  renderDesktopStatus();
};
let desktopPendingWrites = 0;
const saveDesktopClip = save;
save = async function (markSelected) {
  desktopPendingWrites++;
  try {
    return await saveDesktopClip(markSelected);
  } finally {
    desktopPendingWrites--;
  }
};
const saveDesktopSettings = saveGlobalSettings;
saveGlobalSettings = async function (refresh = true) {
  const result = await saveDesktopSettings(refresh);
  if (result !== false) {
    desktopPreviewScale = null;
    applyDesktopScale();
  }
  return result;
};
buildDesktopWorkspaces();

const manageDetections = document.createElement("button");
manageDetections.type = "button";
manageDetections.textContent = "Manage detections";
document.getElementById("statusPause").after(manageDetections);

const detectionDialog = document.createElement("dialog");
detectionDialog.className = "detection-manager";
detectionDialog.setAttribute("aria-labelledby", "detectionManagerHeading");
detectionDialog.innerHTML = `
  <h2 id="detectionManagerHeading">Detection queue</h2>
  <p aria-live="polite" data-queue-message></p>
  <div data-queue-list></div>
  <div class="project-actions">
    <button type="button" data-selected>Remove selected</button>
    <button type="button" class="danger" data-all>Remove all</button>
    <form method="dialog"><button>Close</button></form>
  </div>`;
document.body.append(detectionDialog);
const queueList = detectionDialog.querySelector("[data-queue-list]");
const queueMessage = detectionDialog.querySelector("[data-queue-message]");
const queueSelected = detectionDialog.querySelector("[data-selected]");
const queueAll = detectionDialog.querySelector("[data-all]");
const queueSelection = new Set();
let removingDetections = false;
let removableDetections = [];

function renderDetectionManager() {
  if (!detectionDialog.open || removingDetections) return;
  const rows = Object.entries(detectionStates)
    .filter(([, job]) => ["queued", "detecting", "cancelling"].includes(job.state))
    .sort(([, a], [, b]) => a.position - b.position);
  removableDetections = rows.filter(([, job]) => job.state !== "cancelling").map(([id]) => id);
  for (const id of queueSelection) {
    if (!removableDetections.includes(id)) queueSelection.delete(id);
  }
  queueSelected.disabled = !queueSelection.size;
  queueAll.disabled = !removableDetections.length;
  const signature = JSON.stringify(rows.map(([id, job]) => [id, job.state, job.position]));
  if (queueList.dataset.signature === signature) return;
  queueList.dataset.signature = signature;
  const byId = new Map(videos.map(video => [String(video.id), video]));
  queueList.replaceChildren(...rows.map(([id, job]) => {
    const label = document.createElement("label");
    const check = document.createElement("input");
    check.type = "checkbox";
    check.checked = queueSelection.has(id);
    check.disabled = job.state === "cancelling";
    check.onchange = () => {
      if (check.checked) queueSelection.add(id);
      else queueSelection.delete(id);
      queueSelected.disabled = !queueSelection.size;
    };
    const name = byId.get(id)?.source;
    label.append(check, `${name ? fileName(name) : `Video #${id}`} · ${job.state}${job.position ? ` #${job.position}` : ""}`);
    return label;
  }));
  if (!rows.length) queueList.textContent = "No active or waiting detections.";
}

async function removeDetectionJobs(ids) {
  if (removingDetections || !ids.length) return;
  removingDetections = true;
  queueSelected.disabled = queueAll.disabled = true;
  let cancelled = 0, failed = 0;
  try {
    for (const id of ids) {
      try {
        const response = await fetch(`/api/videos/${id}/detect`, {method: "DELETE"});
        if (!response.ok) throw new Error("Cancellation failed");
        if ((await response.json()).cancelled) cancelled++;
        queueSelection.delete(id);
      } catch {
        failed++;
      }
    }
    queueMessage.textContent = `${cancelled} removed or stopping${failed ? `, ${failed} failed` : ""}.`;
    await refreshDetectionState();
  } finally {
    removingDetections = false;
    delete queueList.dataset.signature;
    renderDetectionManager();
  }
}
queueSelected.onclick = () => removeDetectionJobs([...queueSelection]);
queueAll.onclick = () => {
  const ids = [...removableDetections];
  if (ids.length && confirm(`Remove all ${ids.length} waiting or running detections?`)) removeDetectionJobs(ids);
};
manageDetections.onclick = async () => {
  detectionDialog.showModal();
  renderDetectionManager();
  await refreshDetectionState();
};

setWorkspace(desktopWorkspace);
applyDesktopScale();
(async () => {
  try {
    const response = await fetch("/api/ui-context");
    if (response.ok) {
      const context = await response.json();
      if (context && Object.keys(context).length) {
        desktopProfile = context;
        desktopProfile.projects ||= {};
        desktopWorkspace = desktopProfile.workspace || "review";
        settingsCategory = desktopProfile.settingsCategory || "matches";
        for (const [property, css] of [
          ["libraryWidth", "library-width"],
          ["inspectorWidth", "inspector-width"],
          ["clipHeight", "clip-pane-height"],
        ]) {
          document.documentElement.style.removeProperty(`--${css}`);
          if (Number.isFinite(desktopProfile[property]))
            document.documentElement.style.setProperty(
              `--${css}`,
              `${desktopProfile[property] / 12}rem`,
            );
        }
      }
    }
    setWorkspace(desktopWorkspace);
  } catch {}
  await loadData();
  if (window.precutToolDesktop && desktopContextReady && activeProject()?.id &&
      (activeProject().input_dir?.trim() || activeProject().id === 1)) {
    scanProjectFolders({ startup: true }).catch(error => {
      desktopMessage = `Startup scan failed: ${error.message}`;
      renderDesktopStatus();
    });
  }
})();
window.flushDesktopContext = async function () {
  if (!desktopContextReady) return { ok: true };
  const end = Date.now() + 2000;
  while (desktopPendingWrites && Date.now() < end)
    await new Promise((resolve) => setTimeout(resolve, 20));
  rememberReview();
  clearTimeout(desktopContextTimer);
  return pushDesktopContext();
};
for (const id of ["batchVegasWidth", "batchVegasHeight", "batchVegasFps"])
  document.getElementById(id).addEventListener("input", renderExportWorkspace);

window.adjustInterfaceScale = async function (step) {
  const value =
    step === 0
      ? 1
      : Math.max(
          0.8,
          Math.min(
            1.5,
            Math.round((Number(appSettings.ui_scale || 1) + step) * 100) / 100,
          ),
        );
  const response = await fetch("/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ settings: { ui_scale: value } }),
  });
  if (response.ok) {
    appSettings = await response.json();
    desktopPreviewScale = null;
    const scaleLabel = document.getElementById("statusScaleValue");
    if (scaleLabel) scaleLabel.textContent = `${Math.round(value * 100)}%`;
    const input = document.getElementById("settingUiScale");
    if (input) input.value = value;
    render();
  }
};
window.precutToolDesktop?.onInterfaceScaleStep?.((step) =>
  window.adjustInterfaceScale(step),
);
clipList.addEventListener("scroll", () => {
  document.querySelector(".table-header").style.transform =
    `translateX(${-clipList.scrollLeft}px)`;
});

const resizeClipTable = document.querySelector(".clip-resizer");
resizeClipTable.onkeydown = (event) => {
  if (!["ArrowUp", "ArrowDown"].includes(event.key)) return;
  event.preventDefault();
  desktopProfile.clipHeight =
    (desktopProfile.clipHeight || 216) + (event.key === "ArrowUp" ? 12 : -12);
  desktopProfile.clipHeight = Math.max(
    118,
    Math.min(400, desktopProfile.clipHeight),
  );
  applyDesktopScale();
  storeDesktopProfile();
};

function showClipActions(clip, trigger) {
  document.getElementById("clipActionMenu")?.remove();
  const menu = document.createElement("div");
  menu.id = "clipActionMenu";
  menu.className = "desktop-popup";
  menu.setAttribute("role", "menu");
  const actions = [
    [
      "Mark for export",
      () => {
        exportSelection.add(clip.id);
        setWorkspace("export");
      },
    ],
    [
      "Export this clip to VEGAS",
      () => {
        selectClip(clip.id);
        exportSelectedClip(clip.id, trigger);
      },
    ],
    [
      "Delete clip",
      () => {
        selectClip(clip.id);
        deleteCurrent();
      },
    ],
  ];
  for (const [label, action] of actions) {
    const button = document.createElement("button");
    button.textContent = label;
    button.setAttribute("role", "menuitem");
    button.onclick = () => {
      menu.remove();
      action();
    };
    menu.append(button);
  }
  document.body.append(menu);
  const rect = trigger.getBoundingClientRect();
  menu.style.left = `${Math.max(0, Math.min(innerWidth - menu.offsetWidth, rect.right - menu.offsetWidth))}px`;
  menu.style.top = `${Math.min(innerHeight - menu.offsetHeight - 30, rect.bottom)}px`;
  menu.querySelector("button").focus();
  setTimeout(
    () =>
      document.addEventListener(
        "click",
        (event) => {
          if (!menu.contains(event.target)) menu.remove();
        },
        { once: true },
      ),
    0,
  );
}
const desktopProjectDashboard = renderProjectView;
renderProjectView = function () {
  desktopProjectDashboard();
  const stats = projectStatistics,
    summary = document.createElement("details");
  summary.className = "dashboard-panel project-statistics";
  const events =
    Object.entries(stats.events || {})
      .map(([kind, count]) => `${escapeHtml(kind)} ${count}`)
      .join(" · ") || "No stored events";
  const selected = projectItems().filter((clip) => clip.status === "selected");
  summary.innerHTML = `<summary>Project statistics · ${selected.length} selected clips</summary><div class="content"><p>${formatClipTime(stats.videos?.source_seconds || 0)} source · ${formatClipTime(stats.clips?.selected_seconds || 0)} selected · ${events}</p><p>VEGAS exports: ${stats.exports?.succeeded || 0} saved / ${stats.exports?.failed || 0} failed · ${stats.final_renders?.confirmed || 0} confirmed final renders</p><table class="desktop-table">${selected.map((clip) => `<tr><td>${escapeHtml(clip.category)}</td><td class="numeric">${formatClipTime(clip.start)} – ${formatClipTime(clip.end)}</td><td><button data-dashboard-clip="${clip.id}">Review</button></td></tr>`).join("") || "<tr><td>No selected clips yet.</td></tr>"}</table></div>`;
  projectView.append(summary);
  summary
    .querySelectorAll("[data-dashboard-clip]")
    .forEach(
      (button) =>
        (button.onclick = () =>
          selectClip(Number(button.dataset.dashboardClip), true)),
    );
};
loadVegasExportHistory = async function () {
  const panel = document.getElementById("vegasExportHistory");
  panel.hidden = false;
  try {
    const response = await fetch(
      `/api/projects/${activeProject().id}/export/history`,
    );
    if (!response.ok) throw new Error("Export history could not be loaded.");
    const jobs = await response.json();
    panel.innerHTML = jobs.length
      ? `<table class="desktop-table"><thead><tr><th>Project file</th><th>Clips</th><th>State</th><th>Created</th><th>Details</th></tr></thead><tbody>${jobs.map((job) => `<tr><td>${escapeHtml(fileName(job.veg_path))}</td><td class="numeric">${job.clip_ids.length}</td><td><span class="pill ${job.state === "failed" ? "failed" : job.state === "succeeded" ? "done" : ""}">${job.state === "succeeded" ? "Saved" : job.state === "failed" ? "Failed" : "In progress"}</span></td><td class="numeric">${escapeHtml(job.created_at)}</td><td><details><summary>Clips & result</summary>${(job.manifest?.clips || []).map((clip) => `<div>${escapeHtml(clip.category || "Clip")} · ${escapeHtml(fileName(clip.source))} · ${formatClipTime(clip.source_in)} – ${formatClipTime(clip.source_out)}</div>`).join("")}${job.error ? `<span class="pill failed">${escapeHtml(job.error)}</span>` : ""}</details></td></tr>`).join("")}</tbody></table>`
      : '<div class="empty-state">No VEGAS exports yet. Saved and failed results will stay here.</div>';
  } catch (error) {
    panel.innerHTML = `<div class="empty-state">${escapeHtml(error.message)}<button id="retryExportHistory">Retry</button></div>`;
    document.getElementById("retryExportHistory").onclick =
      loadVegasExportHistory;
  }
};
const desktopExportPresentation = renderExportWorkspace;
renderExportWorkspace = function () {
  desktopExportPresentation();
  if (desktopWorkspace !== "export") return;
  let target = document.getElementById("exportDestination");
  if (!target) {
    target = document.createElement("div");
    target.id = "exportDestination";
    target.className = "export-summary";
    document.getElementById("exportSummary").before(target);
  }
  const project = activeProject();
  target.innerHTML = `<strong>VEGAS output</strong><br>${escapeHtml(project.effective_paths?.export_dir || project.export_dir || "exports")}<br><span class="panel-subtitle">A unique project filename is created for each export.</span><br><button id="changeExportProjectSettings">Change project defaults</button>`;
  target.querySelector("button").onclick = () => {
    setWorkspace("projects");
    app.classList.add("project-details-open");
    if (app.classList.contains("compact-layout"))
      toggleCompactDrawer("inspector");
  };
};

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    document.getElementById("clipActionMenu")?.remove();
    const sourceMenu = document.querySelector(".source-actions");
    if (sourceMenu) sourceMenu.open = false;
  }
});
document.getElementById("statusQueue").setAttribute("role", "button");
document.getElementById("statusQueue").tabIndex = 0;
const showDetectionErrors = () => {
  if (!Object.values(detectionStates).some((state) => state.state === "failed"))
    return;
  setWorkspace("review");
  sourceStateFilter = "failed";
  document.getElementById("sourceStateFilter").value = "failed";
  mediaMode = "videos";
  renderVideoList();
  rememberReview();
};
document.getElementById("statusQueue").onclick = showDetectionErrors;
document.getElementById("statusQueue").onkeydown = (event) => {
  if (["Enter", " "].includes(event.key)) {
    event.preventDefault();
    showDetectionErrors();
  }
};
