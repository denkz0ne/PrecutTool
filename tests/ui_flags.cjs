const assert=require('node:assert/strict');
const path=require('node:path');
const {chromium,_electron}=require('playwright');
(async()=>{
  let browser,desktop,page;
  if(process.argv[2]==='--exe'){
    assert(process.argv[4]==='--profile' && process.argv[5]);
    desktop=await _electron.launch({executablePath:path.resolve(process.argv[3]),env:{...process.env,PRECUTTOOL_USER_DATA:path.resolve(process.argv[5]),PRECUTTOOL_SKIP_LEGACY_IMPORT_PROMPT:'1'},timeout:90000});page=await desktop.firstWindow();
  }else{
    browser=await chromium.launch({...(process.env.PRECUTTOOL_TEST_BROWSER==='chromium'?{}:{channel:'chrome'}),headless:true});page=await browser.newPage({viewport:{width:1600,height:950}});
    await page.goto(process.argv[2] || 'http://127.0.0.1:58736/');
  }
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  try{
    await page.waitForFunction(()=>typeof setWorkspace==='function' && typeof setReviewFlag==='function' && projectVideos().length>0);
    await page.evaluate(()=>{setWorkspace('review');sourceStateFilter='all';selectVideo(projectVideos()[0].source);renderVideoList();});
    await page.waitForFunction(()=>player.readyState>=2);
    await page.locator('#mediaModeVideos').click();
    await page.locator('#sourceStateFilter').selectOption('all');
    await page.locator('#videoSearch').fill('');
    await page.evaluate(()=>{exportSelection.clear();rememberReview();});
    await page.evaluate(()=>{player.pause();player.currentTime=7;});
    const original=await page.evaluate(()=>({id:activeId,source:currentSource,notes:activeItem().notes,tags:activeItem().tags,start:activeItem().start,end:activeItem().end}));
    await page.locator('#notes').fill('Unsaved text stays local while flagging');
    await page.locator('#flag-rejected').click();
    await page.waitForFunction(()=>activeItem()?.status==='rejected' && !flagWritePending);
    assert.equal(await page.locator('#notes').inputValue(),'Unsaved text stays local while flagging');
    const stored=await page.evaluate(async id=>(await(await fetch('/api/highlights')).json()).find(row=>row.id===id),original.id);
    assert.equal(stored.notes,original.notes);assert.equal(stored.tags,original.tags);assert.equal(stored.start,original.start);assert.equal(stored.end,original.end);
    await page.locator('#flag-selected').click();await page.waitForFunction(()=>activeItem()?.status==='selected' && !flagWritePending);
    let releaseSnapshot, snapshotReady;
    const releasePromise=new Promise(resolve=>{releaseSnapshot=resolve;});
    const snapshotPromise=new Promise(resolve=>{snapshotReady=resolve;});
    await page.route('**/api/highlights',async route=>{const response=await route.fetch();snapshotReady();await releasePromise;await route.fulfill({response});});
    await page.evaluate(()=>{window.flagRefreshTest=loadData();});await snapshotPromise;
    await page.locator('#flag-draft').click();await page.waitForFunction(()=>activeItem()?.status==='draft' && !flagWritePending);
    releaseSnapshot();await page.evaluate(()=>window.flagRefreshTest);await page.unroute('**/api/highlights');
    assert.equal(await page.evaluate(()=>activeItem()?.status),'draft','An older refresh must not undo a newer flag');
    // Focus a different source row. Space plays the current preview, never opens that row.
    await page.locator('#videoList .video-row').nth(1).focus();
    await page.waitForFunction(()=>desktopPendingWrites===0);
    const bindings=await page.evaluate(()=>appSettings.keyboard_shortcuts || {});
    const applyBindings=async values=>page.evaluate(async keyboard_shortcuts=>{
      const response=await fetch('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({settings:{keyboard_shortcuts}})});
      if(!response.ok)throw new Error(await response.text());
      appSettings=await response.json();await loadData();
    },values);
    await applyBindings({...bindings,play:'KeyJ'});
    await page.keyboard.press('Space');assert.equal(await page.evaluate(()=>player.paused),true);
    assert.equal(await page.evaluate(()=>currentSource),original.source);assert.equal(await page.evaluate(()=>detectionSelection.size),0);
    await page.keyboard.press('j');await page.waitForFunction(()=>!player.paused);await page.keyboard.press('j');await page.waitForFunction(()=>player.paused);
    await applyBindings({...bindings,play:''});
    await page.keyboard.press('Space');assert.equal(await page.evaluate(()=>player.paused),true);assert.equal(await page.evaluate(()=>detectionSelection.size),0);
    await applyBindings({...bindings,play:'Space'});
    await page.keyboard.press('Space');await page.waitForFunction(()=>!player.paused);
    assert.equal(await page.evaluate(()=>currentSource),original.source);
    assert.equal(await page.evaluate(()=>detectionSelection.size),0);
    await page.keyboard.press('Control+Space');
    assert.equal(await page.evaluate(()=>detectionSelection.size),1);assert.equal(await page.evaluate(()=>player.paused),false);
    await page.keyboard.press('Shift+Space');assert.equal(await page.evaluate(()=>detectionSelection.size),0);
    await page.keyboard.press('Space');await page.waitForFunction(()=>player.paused);
    // Keyboard flags work with list/control focus, but preserve text entry.
    await page.keyboard.press('p');await page.waitForFunction(()=>activeItem()?.status==='selected' && !flagWritePending);
    await page.keyboard.press('u');await page.waitForFunction(()=>activeItem()?.status==='draft' && !flagWritePending);
    await page.keyboard.press('Shift+x');await page.waitForFunction(()=>activeItem()?.status==='rejected' && !flagWritePending);
    await page.keyboard.press('m');await page.waitForFunction(()=>activeItem()?.status==='candidate' && !flagWritePending);
    await page.locator('#notes').focus();const textBefore=await page.locator('#notes').inputValue();await page.keyboard.press('Space');
    assert.equal(await page.evaluate(()=>player.paused),true);
    assert.equal((await page.locator('#notes').inputValue()).length,textBefore.length+1);
    await page.locator('#videoList .detect-checkbox').first().focus();
    await page.keyboard.press('Space');await page.waitForFunction(()=>!player.paused);
    assert.equal(await page.evaluate(()=>detectionSelection.size),0);
    await page.keyboard.press('Control+Space');assert.equal(await page.evaluate(()=>detectionSelection.size),1);
    await page.keyboard.press('Space');await page.waitForFunction(()=>player.paused);
    await page.keyboard.down('Space');await page.waitForFunction(()=>!player.paused);
    await page.keyboard.down('Space');assert.equal(await page.evaluate(()=>player.paused),false);await page.keyboard.up('Space');
    assert.equal(await page.evaluate(()=>detectionSelection.size),1);
    await page.keyboard.press('Space');await page.waitForFunction(()=>player.paused);
    const clipRow=page.locator('#clipList [data-virtual-index] [data-select-clip]').nth(1);
    await clipRow.focus();const active=await page.evaluate(()=>activeId);
    await page.keyboard.press('Control+Space');assert.equal(await page.evaluate(()=>exportSelection.size),1);
    await page.keyboard.press('Space');await page.waitForFunction(()=>!player.paused);assert.equal(await page.evaluate(()=>activeId),active);
    await page.keyboard.press('Space');await page.waitForFunction(()=>player.paused);
    await page.evaluate(()=>setWorkspace('settings'));
    await page.locator('#showSettings').focus();await page.keyboard.press('Space');await page.waitForFunction(()=>!player.paused);
    await page.keyboard.press('Space');await page.waitForFunction(()=>player.paused);
    await page.locator('[data-settings-category="shortcuts"]').click();
    await page.locator('[data-shortcut="mute"]').click();await page.keyboard.press('Space');
    assert.equal(await page.evaluate(()=>player.paused),true);await page.keyboard.press('Escape');
    await page.evaluate(()=>setWorkspace('review'));await page.screenshot({path:'work/ui-flags-proof.png'});
    if(desktop){
      await page.waitForFunction(()=>desktopPendingWrites===0);
      await desktop.close();
      desktop=await _electron.launch({executablePath:path.resolve(process.argv[3]),env:{...process.env,PRECUTTOOL_USER_DATA:path.resolve(process.argv[5]),PRECUTTOOL_SKIP_LEGACY_IMPORT_PROMPT:'1'},timeout:90000});
      page=await desktop.firstWindow();page.on('pageerror',e=>errors.push(e.message));
      await page.waitForFunction(id=>typeof activeItem==='function' && activeItem()?.id===id && activeItem()?.status==='candidate',original.id);
    }
    assert.deepEqual(errors,[]);console.log('Flags and global Space passed: durable choices, no metadata overwrite, row/checkbox/button focus, modifier batch selection, text entry and cross-workspace playback.');
  }catch(error){
    console.error(await page.evaluate(async()=>({uiStatus:activeItem()?.status,flagWritePending,workspace:desktopWorkspace,focus:document.activeElement?.outerHTML.slice(0,250),bindings:shortcutValues(),stored:(await(await fetch('/api/highlights')).json()).find(row=>row.id===activeId)?.status})));
    throw error;
  }finally{if(desktop)await desktop.close();if(browser)await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
