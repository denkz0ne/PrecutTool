/* Run against scripts/create_ui_fixture.py; screenshots contain synthetic data only.
 * NODE_PATH may point to the bundled development Playwright package.
 * --exe <packaged executable> --profile <isolated profile> exercises the real desktop app.
 */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium, _electron } = require("playwright");
const option = (name) => {
  const i = process.argv.indexOf(name);
  return i < 0 ? null : process.argv[i + 1];
};
const output = path.resolve(option("--screenshots") || "work/ui-acceptance");
fs.mkdirSync(output, { recursive: true });
let browser, electronApp, page;
const failures = [];

async function launch() {
  if (option("--exe")) {
    assert(
      option("--profile"),
      "Packaged acceptance requires an explicit isolated profile",
    );
    electronApp = await _electron.launch({
      executablePath: path.resolve(option("--exe")),
      args: [],
      env: {
        ...process.env,
        PRECUTTOOL_USER_DATA: path.resolve(option("--profile")),
        PRECUTTOOL_SKIP_LEGACY_IMPORT_PROMPT: "1",
      },
      timeout: 90000,
    });
    page = await electronApp.firstWindow();
  } else {
    browser = await chromium.launch({
      ...(process.env.PRECUTTOOL_TEST_BROWSER === "chromium"
        ? {}
        : { channel: "chrome" }),
      headless: true,
    });
    page = await browser.newPage({ viewport: { width: 1600, height: 950 } });
    await page.addInitScript(() => {
      window.__uncaughtDetails = [];
      window.addEventListener("error", event => window.__uncaughtDetails.push({
        message: event.message, filename: event.filename, line: event.lineno,
        column: event.colno, stack: event.error?.stack || "",
      }));
    });
    page.on("pageerror", (error) => failures.push(error.stack || error.message));
    const url = option("--url") || "http://127.0.0.1:58720/";
    for (let attempt = 0; ; attempt++) {
      try {
        await page.goto(url);
        break;
      } catch (error) {
        if (attempt >= 40) throw error;
        await new Promise((resolve) => setTimeout(resolve, 250));
      }
    }
  }
  page.on("pageerror", (error) => failures.push(error.stack || error.message));
  try {
    await page.waitForFunction(
      () =>
        typeof videos !== "undefined" &&
        videos.length === 3 &&
        currentVideo() &&
        document.querySelector("#showExport"),
    );
  } catch (error) {
    console.error(
      "UI bootstrap diagnostics",
      await page.evaluate(() => ({
        videoCount: typeof videos === "undefined" ? null : videos.length,
        clipCount: typeof items === "undefined" ? null : items.length,
        projectCount: typeof projects === "undefined" ? null : projects.length,
        message: document.getElementById("appMessage")?.textContent,
      })),
      failures,
    );
    await page.screenshot({ path: path.join(output, "startup-failure.png") });
    throw error;
  }
}
async function resize(width, height) {
  if (electronApp)
    await electronApp.evaluate(
      ({ BrowserWindow }, { width, height }) =>
        BrowserWindow.getAllWindows()[0].setContentSize(width, height),
      { width, height },
    );
  else await page.setViewportSize({ width, height });
  await page.waitForTimeout(150);
}
async function screenshot(name) {
  await page.waitForTimeout(200);
  assert.equal(
    await page.locator(".toolbar-mode:visible").count(),
    1,
    "Exactly one workspace toolbar must be visible",
  );
  await page.screenshot({ path: path.join(output, name + ".png") });
}
async function video(index) {
  await page.evaluate((i) => selectVideo(projectVideos()[i].source), index);
  await page.waitForFunction(() => player.readyState >= 1);
  await page.waitForTimeout(100);
}
async function sourceTime(time) {
  await page.evaluate((time) => {
    player.currentTime = time;
    rememberReview();
  }, time);
  await page.waitForFunction(
    (time) => Math.abs(player.currentTime - time) < 0.15,
    time,
  );
}
async function assertTime(time) {
  await page.waitForFunction(
    (time) => Math.abs(player.currentTime - time) < 0.2,
    time,
  );
}
async function api(url) {
  return page.evaluate(async (url) => {
    const response = await fetch(url);
    return response.json();
  }, url);
}

(async () => {
  try {
    await launch();
    await resize(1600, 950);
    await page.evaluate(() => setWorkspace("review"));
    await video(0);
    await page.evaluate(() => {
      sourceStateFilter = "all";
      document.getElementById("sourceStateFilter").value = "all";
      renderVideoList();
    });
    assert(!(await page.locator("#reviewStatusFilters").isVisible()));
    await page.waitForFunction(
      () => document.querySelectorAll(".event-marker").length === 6,
    );
    await page.locator("#applyProposal").click();
    await page.waitForFunction(
      () => timelineEvents.some((event) => event.timestamp === 92),
      null,
      { timeout: 5000 },
    );
    assert(
      (await page.locator(".event-marker").filter({ hasText: "" }).count()) >=
        7,
    );
    await page.evaluate(
      () => (document.getElementById("clipInspector").scrollTop = 0),
    );
    assert.match(
      await page.locator("#detectEvents").textContent(),
      /^Redetect(?: events)?$/,
    );
    const density = await page.evaluate(() => ({
      rows: [...clipList.querySelectorAll(".clip-navigator-row")].map(
        (row) => row.getBoundingClientRect().height,
      ),
      height: clipList.clientHeight,
      thumbs: clipList.querySelectorAll("img").length,
      zoom: getComputedStyle(document.documentElement).zoom,
    }));
    assert(
      density.rows.every((height) => height >= 28 && height <= 32),
      JSON.stringify(density),
    );
    assert(density.height >= 150);
    assert.equal(density.thumbs, 0);
    assert.equal(Number(density.zoom), 1);
    await page.evaluate(() => {
      window.acceptanceTimelineEvents = timelineEvents;
      timelineEvents = [
        ...timelineEvents,
        { timestamp: 13, event_type: "headshot" },
        { timestamp: 13, event_type: "headshot" },
      ];
      renderTimeline();
    });
    const sameTime = await page
      .locator(".event-marker")
      .evaluateAll((markers) =>
        markers
          .filter((marker) => marker.title.includes("0:13.00"))
          .map((marker) => marker.getBoundingClientRect().x),
      );
    assert.equal(sameTime.length, 2);
    assert.notEqual(sameTime[0], sameTime[1]);
    await page.evaluate(() => {
      timelineEvents = window.acceptanceTimelineEvents;
      renderTimeline();
    });
    if (electronApp) {
      await electronApp.evaluate(({ BrowserWindow }) => {
        const win = BrowserWindow.getAllWindows()[0];
        win.focus();
        win.webContents.sendInputEvent({
          type: "keyDown",
          keyCode: "=",
          modifiers: ["control"],
        });
        win.webContents.sendInputEvent({
          type: "keyUp",
          keyCode: "=",
          modifiers: ["control"],
        });
      });
      await page.waitForFunction(() => Number(appSettings.ui_scale) === 1.05);
      assert.equal(
        await electronApp.evaluate(({ BrowserWindow }) =>
          BrowserWindow.getAllWindows()[0].webContents.getZoomFactor(),
        ),
        1,
      );
      await electronApp.evaluate(({ Menu }) =>
        Menu.getApplicationMenu()
          .items.find((item) => item.label === "View")
          .submenu.items[2].click(),
      );
      await page.waitForFunction(() => Number(appSettings.ui_scale) === 1);
    }
    const timecode = page.locator("#sourceTimecode");
    assert(await timecode.isVisible());
    const timecodeLayout = await page.evaluate(() => ({
      title: sourceTitle.getBoundingClientRect().toJSON(),
      timecode: sourceTimecode.getBoundingClientRect().toJSON(),
      actions: document.querySelector("#clipToolbar .toolbar-right").getBoundingClientRect().toJSON(),
      timecodeSize: parseFloat(getComputedStyle(sourceTimecode).fontSize),
      titleSize: parseFloat(getComputedStyle(sourceTitle).fontSize),
    }));
    assert(timecodeLayout.title.right <= timecodeLayout.timecode.left);
    assert(timecodeLayout.timecode.right <= timecodeLayout.actions.left);
    assert(timecodeLayout.timecodeSize > timecodeLayout.titleSize);
    const startTimecode = await timecode.textContent();
    await page.evaluate(() => {
      player.pause();
      player.currentTime += player.currentTime > 1 ? -1 : 1;
    });
    await page.waitForFunction(
      (previous) => sourceTimecode.textContent !== previous,
      startTimecode,
    );
    await screenshot("review-desktop");
    // Real editing APIs, including boundary drag, tags and match correction.
    await page.locator("#category").fill("Storm · Edited highlight");
    await page.locator("#save").click();
    await page.waitForFunction(
      () =>
        activeItem()?.category === "Storm · Edited highlight" &&
        desktopPendingWrites === 0,
    );
    await page.locator("#tagInput").fill("reviewed");
    await page.locator("#addTagButton").click();
    await page.waitForFunction(
      () =>
        activeItem()?.tags.includes("reviewed") && desktopPendingWrites === 0,
    );
    await page.locator("#flag-candidate").click();
    await page.waitForFunction(
      () => activeItem()?.status === "candidate" && desktopPendingWrites === 0,
    );
    const previousClip = await page.evaluate(() => activeId);
    const previousEnd = await page.evaluate(() => Number(activeItem().end));
    const edge = page.locator(".trim-window.active .clip-edge.end"),
      box = await edge.boundingBox();
    assert(box);
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    await page.mouse.move(box.x + 28, box.y + box.height / 2, { steps: 8 });
    await page.mouse.up();
    await page.waitForFunction(
      (previous) =>
        Number(activeItem().end) > previous + 0.5 && desktopPendingWrites === 0,
      previousEnd,
    );
    assert.equal(await page.evaluate(() => activeId), previousClip);
    const changedRange = await page.evaluate(() => ({
      start: activeItem().start,
      end: activeItem().end,
    }));
    await page.locator("#changeVideoMatch").click();
    await page.locator("#videoMatchSelect").selectOption("demo-2");
    await page.locator("#saveVideoMatch").click();
    await page.waitForFunction(() => currentVideo().match_id === "demo-2");
    await sourceTime(21);
    await video(1);
    await sourceTime(33);
    await video(2);
    await sourceTime(45);
    await video(0);
    await assertTime(21);
    await video(1);
    await assertTime(33);
    await video(2);
    await assertTime(45);
    await video(0);
    await assertTime(21);
    const beforeErrorNavigation = await page.evaluate(
      () => activeItem().status,
    );
    await page.locator("#statusQueue").focus();
    await page.keyboard.press("Enter");
    assert.equal(
      await page.evaluate(() => activeItem().status),
      beforeErrorNavigation,
    );
    assert.equal(
      await page.locator("#sourceStateFilter").inputValue(),
      "failed",
    );
    await page.locator("#sourceStateFilter").selectOption("new");
    await page.locator("#showProject").click();
    await page.waitForFunction(
      () =>
        document.querySelector(".render-thumb")?.complete &&
        document.querySelector(".render-thumb")?.naturalWidth > 0,
    );
    await screenshot("project-desktop");
    await page.locator("#continueReviewTop").click();
    await assertTime(21);
    assert.equal(await page.locator("#sourceStateFilter").inputValue(), "new");
    // Persisted video completion and clip review state.
    const before = await page.evaluate(() => currentVideo().review_status);
    await page.locator("#markDoneTop").click();
    await page.waitForFunction(
      (before) => currentVideo().review_status !== before,
      before,
    );
    if (before === "done")
      assert.equal(
        await page.evaluate(() => currentVideo().review_status),
        "in_progress",
      );
    // The ordered export uses the actual assembly preflight with the native launch mocked.
    const expected = await page.evaluate(() => {
      const ids = projectItems().filter(clip => clip.status === "selected").slice(0, 4).map(clip => clip.id);
      exportSelection = new Set(ids);
      setWorkspace("export");
      return ids;
    });
    const blocks = page.locator("#assemblyItems button");
    await page.waitForFunction(() => document.querySelectorAll("#assemblyItems button").length === 4);
    assert.equal(await page.locator("#assemblyLibraryRows input:checked").count(), 4);
    assert.equal(await page.locator("#showAssembly").count(), 0);
    await page.locator("#assemblyPreviewCanvas").waitFor({state: "visible"});
    await page.getByRole("button", {name: "Play clip", exact: true}).click();
    await page.waitForFunction(() => Number(document.getElementById("assemblyPreviewTime").value) > 0.1);
    await page.getByRole("button", {name: "Pause clip", exact: true}).click();
    await blocks.nth(1).press("Alt+ArrowLeft");
    [expected[0], expected[1]] = [expected[1], expected[0]];
    const order = () => blocks.evaluateAll(nodes => nodes.map(node => Number(node.dataset.id)));
    assert.deepEqual(await order(), expected);
    const boxes = await blocks.evaluateAll(nodes => nodes.map(node => node.getBoundingClientRect().toJSON()));
    for (let i = 1; i < boxes.length; i++) {
      assert(Math.abs(boxes[i].left - boxes[i - 1].right) < 1, "Consecutive clips share a cut");
    }
    await page.locator("#assemblyZoomIn").click();
    const zoom = await page.locator("#assemblyZoom").inputValue();
    await page.locator("#assemblySearch").fill("remember this");
    await blocks.first().dblclick();
    await page.waitForFunction(id => activeId === id && desktopWorkspace === "review", expected[0]);
    await page.locator("#showExport").click();
    await page.waitForFunction(id => Number(document.querySelector("#assemblyItems .selected")?.dataset.id) === id, expected[0]);
    assert.equal(await page.locator("#assemblySearch").inputValue(), "remember this");
    assert.equal(await page.locator("#assemblyZoom").inputValue(), zoom);
    await page.locator("#assemblySearch").clear();
    await page.locator("#assemblyZoomFit").click();
    await page.locator("#assemblyName").fill("Acceptance export");
    await page.locator("#assemblyFPS").selectOption("60");
    await page.waitForFunction(() => document.getElementById("assemblyStatus").textContent === "Saved");
    await page.reload();
    await page.locator("#showExport").click();
    await page.waitForFunction(() => document.querySelectorAll("#assemblyItems button").length === 4);
    assert.deepEqual(await order(), expected);
    assert.equal(await page.locator("#assemblyName").inputValue(), "Acceptance export");
    assert.equal(await page.locator("#assemblyFPS").inputValue(), "60");
    await screenshot("export-desktop");
    let requested;
    await page.route("**/api/projects/*/assembly/export", async route => {
      requested = route.request().postDataJSON();
      await route.fulfill({json: {ok: true, veg_path: "Acceptance export.veg"}});
    });
    await page.locator("#assemblyExport").click();
    await page.waitForFunction(() => document.getElementById("assemblyStatus").textContent.includes("Acceptance export.veg"));
    assert.deepEqual(requested.draft.items.map(item => item.clip_id), expected);
    assert.equal(requested.draft.project_name, "Acceptance export");
    assert.equal(requested.draft.markers, false);
    assert.match(requested.plan_id, /^[0-9a-f]{64}$/);
    await page.locator("#showSettings").click();
    for (const section of ['detector', 'exportprofiles']) {
      await page.locator(`[data-settings-category="${section}"]`).click();
      await page.locator('#saveWorkflow').waitFor({ state: 'visible' });
    }
    await page.locator('[data-settings-category="appearance"]').click();
    assert(await page.locator('#settingUiScale').isVisible(), 'Basic settings survive advanced category switches');
    await page.locator('[data-settings-category="shortcuts"]').click();
    assert(await page.locator('#saveShortcuts').isVisible(), 'Shortcut settings remain visible after workflow settings');
    assert.equal(await page.locator('[data-shortcut]').count(), 72);
    await page.locator('[data-settings-category="matches"]').click();
    await screenshot("settings-desktop");
    await page.locator('[data-settings-category="naming"]').click();
    const naming = await page.locator("#settingClipNamePattern").inputValue();
    await page
      .locator("#settingClipNamePattern")
      .fill(naming + " {clip_number}");
    await page.locator('[data-settings-category="matches"]').click();
    await page.locator('[data-settings-category="naming"]').click();
    assert.equal(
      await page.locator("#settingClipNamePattern").inputValue(),
      naming + " {clip_number}",
    );
    await page.locator("#revertGlobalSettings").click();
    assert.equal(await page.locator("#revertGlobalSettings").count(), 1);
    assert.equal(
      await page.locator("#settingClipNamePattern").inputValue(),
      naming,
    );
    await page
      .locator("#settingClipNamePattern")
      .evaluate((input) => input.setSelectionRange(0, 0));
    await page.locator('[data-naming-token="map"]').click();
    assert.equal(
      await page.locator("#settingClipNamePattern").inputValue(),
      "{map}" + naming,
    );
    await page.locator("#revertGlobalSettings").click();
    // UI scale affects controls and typography, never the whole page or source ratio.
    await page.locator('[data-settings-category="appearance"]').click();
    for (const [scale, width, height] of [
      [0.8, 1100, 760],
      [1, 960, 640],
      [1.25, 1280, 800],
      [1.5, 960, 700],
      [1.5, 1000, 1300],
      [1, 1920, 720],
    ]) {
      await page.locator("#settingUiScale").fill(String(scale));
      await page.locator("#saveGlobalSettings").click();
      await page.waitForFunction(
        (scale) => Number(appSettings.ui_scale) === scale,
        scale,
      );
      await resize(width, height);
      await page.evaluate(() => setWorkspace("review"));
      const layout = await page.evaluate(() => ({
        zoom: Number(getComputedStyle(document.documentElement).zoom),
        font: parseFloat(getComputedStyle(category).fontSize),
        scale: appSettings.ui_scale,
        width: document.documentElement.scrollWidth,
        height: document.documentElement.scrollHeight,
        viewport: innerWidth,
        viewportHeight: innerHeight,
        player: player.getBoundingClientRect().toJSON(),
        compact: app.classList.contains("compact-layout"),
      }));
      assert.equal(layout.zoom, 1);
      assert(Math.abs(layout.font - 12 * scale) < 0.3, JSON.stringify(layout));
      assert(layout.width <= width + 1, JSON.stringify(layout));
      assert(layout.height <= height + 1, JSON.stringify(layout));
      assert(
        layout.player.width > 0 && layout.player.height > 30,
        JSON.stringify(layout),
      );
      await screenshot(`review-${width}x${height}-scale-${scale}`);
      if (layout.compact) {
        await page.locator("#toggleSources").click();
        assert(await page.locator(".media-panel").isVisible());
        await page.locator("#toggleSources").click();
        await page.locator("#showRight").click();
        assert(await page.locator(".inspector-panel").isVisible());
        await page.locator("#showRight").click();
      }
      for (const workspace of ["projects", "export", "settings"]) {
        await page.evaluate((w) => setWorkspace(w), workspace);
        assert(
          (await page.evaluate(() => document.documentElement.scrollWidth)) <=
            width + 1,
        );
        await screenshot(`${workspace}-${width}x${height}-scale-${scale}`);
      }
      if (await page.locator("#settingsCategoriesToggle").isVisible())
        await page.locator("#settingsCategoriesToggle").click();
      await page.locator('[data-settings-category="appearance"]').click();
      if (await page.locator("#settingsCategoriesToggle").isVisible())
        await page.locator("#settingsCategoriesToggle").click();
    }
    await page.locator("#settingUiScale").fill("1");
    await page.locator("#saveGlobalSettings").click();
    await resize(1600, 950);
    await page.evaluate(() => setWorkspace("review"));
    await video(0);
    await sourceTime(21);
    // Thousands of rows render a bounded visible subset, including far scroll positions.
    await page.evaluate(() => {
      window.acceptanceRealVideos = videos;
      const original = videos[0];
      videos = [
        ...videos,
        ...Array.from({ length: 5000 }, (_, i) => ({
          ...original,
          id: 1000 + i,
          sha256: "large-" + i,
          source:
            "Synthetic library / Capture " +
            String(i).padStart(5, "0") +
            ".mp4",
          review_status: "new",
          clip_count: 0,
        })),
      ];
      sourceStateFilter = "all";
      videoSearch.value = "";
      renderVideoList();
      videoList.scrollTop = 100000;
      renderVideoList();
    });
    assert((await page.locator("#videoList .video-row").count()) < 50);
    await screenshot("review-large-library");
    await page.evaluate(() => {
      videos = window.acceptanceRealVideos;
      sourceStateFilter = "new";
      renderVideoList();
      rememberReview();
    });
    await page.evaluate(() => setWorkspace("projects"));
    await page.locator('[data-project-id="2"]').click();
    await page.waitForFunction(
      () => activeProjectId === 2 && projectVideos().length === 0,
    );
    await screenshot("empty-project");
    await page.locator("#continueReviewTop").click();
    assert(await page.locator("#emptyScanSources").isVisible());
    await screenshot("empty-review");
    await page.evaluate(() => {
      projectSelector.value = "1";
      projectSelector.onchange();
    });
    await page.waitForFunction(
      () => activeProjectId === 1 && projectVideos().length === 3,
    );
    await video(0);
    await sourceTime(21);
    await page.evaluate(
      (clip) => {
        activeId = clip.id;
        workStart = clip.start;
        workEnd = clip.end;
        rememberReview();
      },
      await page.evaluate(() => sourceItems()[0]),
    );
    // Wait for the acknowledged profile write before simulating a restart.
    await page.evaluate(() => window.flushDesktopContext());
    if (electronApp) {
      await electronApp.close();
      electronApp = null;
      await launch();
    } else await page.reload();
    await page.waitForFunction(() =>
      currentVideo()?.source.includes("Capture 01"),
    );
    await assertTime(21);
    assert.equal(await page.locator("#sourceStateFilter").inputValue(), "new");
    const persisted = await api("/api/highlights");
    const edited = persisted.find(
      (clip) => clip.category === "Storm · Edited highlight",
    );
    assert(edited && edited.tags.includes("reviewed"));
    assert.equal(edited.status, "candidate");
    assert.equal(edited.end, changedRange.end);
    assert.equal(edited.start, changedRange.start);
    assert.equal(
      (await api("/api/videos")).find((video) =>
        video.source.includes("Capture 01"),
      ).match_id,
      "demo-2",
    );
    if (failures.length) console.error("Browser page errors:", JSON.stringify({ failures, details: await page.evaluate(() => window.__uncaughtDetails) }, null, 2));
    assert.deepEqual(failures, []);
    console.log(
      "UI acceptance passed: desktop composition, editing/dragging, 3-video context, categorized settings, real preflight cancel, scale/ratios, compact panes, 5000-row virtualization, empty/error states and restart persistence.",
    );
  } finally {
    if (electronApp) await electronApp.close();
    if (browser) await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
