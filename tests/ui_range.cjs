const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium, _electron } = require('playwright');
(async () => {
  const packaged = process.argv[2] === '--exe';
  let browser, desktop, page;
  if (packaged) {
    assert(process.argv[4] === '--profile' && process.argv[5], 'An isolated profile is required');
    desktop = await _electron.launch({executablePath:path.resolve(process.argv[3]),env:{...process.env,PRECUTTOOL_USER_DATA:path.resolve(process.argv[5]),PRECUTTOOL_SKIP_LEGACY_IMPORT_PROMPT:'1'},timeout:90000});
    page = await desktop.firstWindow();
  } else {
    browser = await chromium.launch({...(process.env.PRECUTTOOL_TEST_BROWSER === 'chromium' ? {} : {channel:'chrome'}),headless:true});
    page = await browser.newPage({viewport:{width:1600,height:950}});
  }
  const errors=[]; page.on('pageerror',e=>errors.push(e.message));
  try {
    if (!packaged) await page.goto(process.argv[2] || 'http://127.0.0.1:58731/');
    await page.waitForFunction(()=>typeof setWorkspace === 'function');
    await page.evaluate(()=>setWorkspace('review'));
    await page.waitForFunction(()=>typeof sourceItems === 'function' && sourceItems().length>0);
    await page.waitForFunction(()=>player.readyState >= 2 && player.duration > 0);
    const before=await page.evaluate(()=>sourceItems().map(c=>({id:c.id,start:c.start,end:c.end})));
    await page.locator('#addTop').click();
    assert(await page.locator('#createRangeClip').isVisible());
    const box=await page.locator('#trim').boundingBox();
    const y=box.y+box.height*.5;
    await page.mouse.move(box.x+box.width*.8,y); await page.mouse.down();
    await page.mouse.move(box.x+box.width*.6,y,{steps:8}); await page.mouse.up();
    const range=await page.evaluate(()=>({start:workStart,end:workEnd,duration:durationLimit()}));
    assert(Math.abs(range.start-range.duration*.6)<.1); assert(Math.abs(range.end-range.duration*.8)<.1);
    await page.locator('#category').fill('Manual draft');
    await page.locator('#notes').fill('Keep draft metadata across refresh');
    await page.locator('#tagInput').fill('manual'); await page.locator('#addTagButton').click();
    await page.evaluate(()=>loadData());
    assert.equal(await page.evaluate(()=>activeId),null, 'Refresh must not select or overwrite an existing clip during draft selection');
    assert.equal(await page.evaluate(()=>workStart),range.start);
    assert.equal(await page.evaluate(()=>workEnd),range.end);
    assert.equal(await page.locator('#category').inputValue(),'Manual draft');
    assert.equal(await page.locator('#notes').inputValue(),'Keep draft metadata across refresh');
    assert((await page.evaluate(()=>tags.value)).includes('manual'));
    await page.evaluate(()=>{player.currentTime=65;setClipBoundary('start');});
    const handle=await page.locator('#startHandle').boundingBox();
    await page.mouse.move(handle.x+handle.width/2,handle.y+handle.height/2);await page.mouse.down();
    await page.mouse.move(handle.x+12,handle.y+handle.height/2,{steps:4});await page.mouse.up();
    assert.equal(await page.locator('#category').inputValue(),'Manual draft');
    assert.equal(await page.locator('#notes').inputValue(),'Keep draft metadata across refresh');
    assert((await page.evaluate(()=>tags.value)).includes('manual'));
    assert.deepEqual(await page.evaluate(()=>sourceItems().map(c=>({id:c.id,start:c.start,end:c.end}))),before);
    await page.locator('#projectSelector').selectOption('2');
    await page.waitForFunction(()=>activeProjectId===2 && !draftRange && !window.precutDraftRangeActive);
    await page.locator('#projectSelector').selectOption('1');
    await page.waitForFunction(()=>activeProjectId===1 && sourceItems().length>0);
    assert.deepEqual(await page.evaluate(ids=>items.filter(c=>ids.includes(c.id)).map(c=>({id:c.id,start:c.start,end:c.end})),before.map(c=>c.id)),before);
    await page.locator('#selectNewRange').click();
    await page.locator('#cancelRange').click();
    assert.deepEqual(await page.evaluate(()=>sourceItems().map(c=>({id:c.id,start:c.start,end:c.end}))),before);
    await page.locator('#selectNewRange').click();
    await page.locator('#start').fill('70'); await page.locator('#end').fill('94');
    await page.locator('#createRangeClip').click();
    await page.waitForFunction(n=>sourceItems().length===n+1 && activeItem()?.start===70 && activeItem()?.end===94,before.length);
    assert.deepEqual(await page.evaluate(ids=>sourceItems().filter(c=>ids.includes(c.id)).map(c=>({id:c.id,start:c.start,end:c.end})),before.map(c=>c.id)),before);
    await page.screenshot({path:'work/ui-range-proof.png'});
    assert.deepEqual(errors,[]); console.log('Manual range passed: reverse drag, cancel, numeric boundaries, new clip persistence, existing clip preservation.');
  } finally { if (desktop) await desktop.close(); if (browser) await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1;});
