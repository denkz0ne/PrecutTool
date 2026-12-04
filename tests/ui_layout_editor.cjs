const assert = require("node:assert/strict");
const { chromium } = require("playwright");

(async () => {
  const browser = await chromium.launch({ headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    await page.goto(process.argv[2] || "http://127.0.0.1:58720/");
    await page.locator("#showLayouts").click();
    await page.waitForFunction(() => document.getElementById("layoutName").value === "Portrait");
    const view = page.locator("#layoutEditor");
    const box = await view.boundingBox();
    assert.equal(await view.evaluate(node => node.tagName), "SECTION", "editor should be a workspace view, not a dialog");
    assert(box && box.width > 1100 && box.height > 700, "editor should fill the main workspace");
    assert.equal(await view.locator(".timeline").count(), 0, "layout editor should not contain a timeline");
    assert.equal(await view.locator("#layoutFrameSeek").count(), 1, "frame seeking is only an illustrative sample control");
    assert.equal(await page.locator("#layoutScale").inputValue(), "100", "output size defaults to 100 percent");
    assert.equal(await view.locator('[data-layout-aspect]').count(), 4);
    await page.locator("[data-layout-aspect='16:9']").click();
    assert.equal(await page.locator("[data-layout-aspect='16:9']").getAttribute("aria-pressed"), "true");
    await page.locator("[data-layout-aspect='16:9']").click();
    assert.equal(await view.locator("[data-layout-aspect][aria-pressed=true]").count(), 0);
    const originalWidth = await page.locator("#layoutWidth").inputValue();
    const originalHeight = await page.locator("#layoutHeight").inputValue();
    await page.locator("#layoutOrientation").click();
    assert.equal(await page.locator("#layoutWidth").inputValue(), originalHeight, "orientation swaps width and height");
    assert.equal(await page.locator("#layoutHeight").inputValue(), originalWidth, "orientation swaps width and height");
    await page.locator("#statusScaleUp").click();
    await page.waitForFunction(() => document.getElementById("statusScaleValue").textContent === "105%");
    await page.locator("#statusScaleReset").click();
    await page.waitForFunction(() => document.getElementById("statusScaleValue").textContent === "100%");
    await page.locator("#layoutName").fill("QA portrait");
    await page.locator("#layoutAdd").click();
    await page.locator("#layoutLayerName").fill("Score HUD");
    await page.locator("#layoutFit").selectOption("cover");
    await page.locator("#layoutSave").click();
    await page.waitForFunction(() => !document.getElementById("layoutArchive").disabled);
    const id = await page.locator("#layoutPresetList").inputValue();
    assert.match(id, /^[0-9a-f]{32}$/);
    await page.locator("#layoutClose").click();
    await page.reload();
    await page.locator("#showLayouts").click();
    await page.locator("#layoutPresetList").selectOption(id);
    assert.equal(await page.locator("#layoutName").inputValue(), "QA portrait");
    await page.locator("#layoutLayerList").selectOption("1");
    assert.equal(await page.locator("#layoutLayerName").inputValue(), "Score HUD");
    assert.equal(await page.locator("#layoutFit").inputValue(), "cover");
    await page.locator("#layoutArchive").click();
    await page.waitForFunction(() => document.getElementById("layoutPresetList").options.length === 1);
    console.log("Full-workspace layout editor, aspect/orientation controls, footer scale, preset persistence and archive passed.");
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
