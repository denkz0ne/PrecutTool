const assert = require("node:assert/strict");
const { chromium } = require("playwright");

(async () => {
  const browser = await chromium.launch({ headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    await page.goto(process.argv[2] || "http://127.0.0.1:58720/");
    await page.locator("#showLayouts").click();
    await page.waitForFunction(() => document.getElementById("layoutName").value === "Portrait");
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
    console.log("Layout editor create, edit, reload and archive passed.");
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
