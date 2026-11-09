const assert=require('node:assert/strict');
const path=require('node:path');
const fs=require('node:fs');
const {chromium,_electron}=require('playwright');
(async()=>{
  let browser,desktop,page;
  if(process.argv[2]==='--exe'){
    assert(process.argv[4]==='--profile' && process.argv[5]);
    desktop=await _electron.launch({executablePath:path.resolve(process.argv[3]),env:{...process.env,PRECUTTOOL_USER_DATA:path.resolve(process.argv[5]),PRECUTTOOL_SKIP_LEGACY_IMPORT_PROMPT:'1'},timeout:90000});page=await desktop.firstWindow();
  }else{
    browser=await chromium.launch({...(process.env.PRECUTTOOL_TEST_BROWSER==='chromium'?{}:{channel:'chrome'}),headless:true});page=await browser.newPage({viewport:{width:1600,height:950}});await page.goto(process.argv[2] || 'http://127.0.0.1:58742/');
  }
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  fs.mkdirSync('work/ui-acceptance',{recursive:true});
  const menu=()=>page.getByRole('menu');
  const action=name=>menu().getByRole('menuitem',{name,exact:true});
  try{
    await page.waitForFunction(()=>typeof showContextMenu==='function' && videos.length>=3 && projects.some(project=>project.id===1));
    await page.evaluate(async()=>{projectSelector.value='1';await projectSelector.onchange();});
    await page.waitForFunction(()=>projectVideos().length>=3);
    await page.evaluate(()=>{setWorkspace('review');sourceStateFilter='all';mediaMode='videos';videoSearch.value='';detectionSelection.clear();exportSelection.clear();selectVideo(projectVideos()[0].source);renderVideoList();player.pause();player.currentTime=7;});
    await page.waitForFunction(()=>player.readyState>=2);
    await page.locator('#mediaModeVideos').click();
    await page.locator('#sourceStateFilter').selectOption('all');
    await page.locator('#videoSearch').fill('');
    await page.evaluate(()=>{videoList.scrollTop=0;renderVideoList();});
    await page.locator('#notes').fill('Unsaved metadata stays here');
    const original=await page.evaluate(()=>({id:activeId,source:currentSource,time:player.currentTime}));
    const other=page.locator('#videoList .video-row').nth(1);
    await other.click({button:'right'});await menu().waitFor();
    assert.deepEqual(await page.evaluate(()=>({id:activeId,source:currentSource,time:player.currentTime})),original);
    await action('Source information').click();assert.equal(await page.locator('#notes').inputValue(),'Unsaved metadata stays here');
    await other.focus();await page.keyboard.press('Shift+F10');await menu().waitFor();
    await page.evaluate(()=>renderVideoList());
    await page.keyboard.press('Space');await page.waitForFunction(()=>!player.paused);
    assert.equal(await page.evaluate(()=>currentSource),original.source);
    assert.equal(await page.evaluate(()=>detectionSelection.size),0);
    await page.keyboard.press('Space');await page.waitForFunction(()=>player.paused);
    await page.keyboard.press('Escape');assert.equal(await menu().count(),0);
    assert.equal(await other.evaluate(element=>document.activeElement===element),true);
    await other.focus();await page.keyboard.press('Shift+F10');await action('Source information').focus();await page.keyboard.press('Enter');assert.equal(await menu().count(),0);
    await other.locator('[data-context-trigger]').click();await action('Select for batch detection').click();
    await other.click({button:'right'});assert.equal(await menu().getByRole('menuitem',{name:'Detect selection (1 sources)',exact:true}).count(),1);await page.keyboard.press('Escape');
    assert.equal(await page.locator('#deleteVideoTop + #addTop').count(),1);
    assert.equal(await page.locator('.source-actions').count(),0);
    // Queue polling leaves unfocused, unsaved inspector edits intact.
    await page.evaluate(()=>refreshDetectionState());
    assert.equal(await page.locator('#notes').inputValue(),'Unsaved metadata stays here');
    // Delay and reject the deletion request so no source file is touched.
    const deleted = await page.evaluate(()=>projectVideos()[1]);
    let releaseDelete;
    const deleteGate = new Promise(resolve=>{releaseDelete=resolve;});
    const deleteUrl = `**/api/videos/${deleted.id}`;
    await page.route(deleteUrl,async route=>{
      if(route.request().method()!=='DELETE')return route.continue();
      await deleteGate;
      await route.fulfill({status:400,json:{detail:'Synthetic delete failure'}});
    });
    page.once('dialog',dialog=>dialog.accept());
    await other.click({button:'right'});
    assert.match(await menu().getByRole('menuitem').last().textContent(),/^Delete video/);
    await action('Delete video').click();
    await page.waitForFunction(id=>!projectVideos().some(video=>video.id===id),deleted.id);
    assert.equal(await page.evaluate(()=>currentSource),original.source);
    releaseDelete();
    await page.waitForFunction(id=>projectVideos().some(video=>video.id===id),deleted.id);
    assert.match(await page.locator('#appMessage').textContent(),/Synthetic delete failure/);
    await page.unroute(deleteUrl);
    // Right click timeline clips never starts dragging or seeks.
    const bounds=await page.evaluate(()=>sourceItems().map(c=>({id:c.id,start:c.start,end:c.end})));
    await page.locator('#trim .trim-window.active').first().click({button:'right'});await menu().waitFor();
    assert.equal(await page.evaluate(()=>clipDrag),null);
    assert.deepEqual(await page.evaluate(()=>sourceItems().map(c=>({id:c.id,start:c.start,end:c.end}))),bounds);
    await action('Duplicate clip').click();await page.waitForFunction(n=>sourceItems().length===n+1,bounds.length);
    assert.equal(await page.locator('#notes').inputValue(),'Unsaved metadata stays here');
    assert.equal(await page.evaluate(()=>activeId),original.id);
    // A refresh replacing arrays while a write is pending must retain its result.
    await page.evaluate(()=>{
      window.contextOriginalFetch=window.fetch;window.contextFlagReady=false;
      window.contextFlagGate=new Promise(resolve=>{window.contextFlagRelease=resolve;});
      window.fetch=async(...args)=>{const response=await window.contextOriginalFetch(...args);if(String(args[0]).endsWith('/flag')){window.contextFlagReady=true;await window.contextFlagGate;}return response;};
      window.contextFlagCheck=contextFlag([activeItem()],'candidate');
    });await page.waitForFunction(()=>window.contextFlagReady);
    assert.equal(await page.locator('#flag-selected').isDisabled(),true);
    await page.evaluate(()=>setReviewFlag('selected'));
    await page.evaluate(()=>{items=items.map(item=>({...item}));window.contextFlagRelease();});await page.evaluate(()=>window.contextFlagCheck);
    await page.evaluate(()=>{window.fetch=window.contextOriginalFetch;});
    assert.equal(await page.evaluate(()=>activeItem().status),'candidate');assert.equal(await page.locator('#notes').inputValue(),'Unsaved metadata stays here');
    await page.locator('#trim .event-marker').first().click({button:'right'});await action('Create padded clip from event').click();
    await page.waitForFunction(n=>sourceItems().length===n+2,bounds.length);
    assert.equal(await page.evaluate(()=>activeId),original.id);
    // Record deletion confirmation defaults to keeping data on cancellation.
    const currentCount=await page.evaluate(()=>items.length);
    page.once('dialog',dialog=>dialog.dismiss());
    await page.locator('#trim .trim-window.active').first().click({button:'right'});await action('Delete clip record').click();
    assert.equal(await page.evaluate(()=>items.length),currentCount);
    // Native text context menus and editing remain available.
    await page.locator('#notes').click({button:'right'});assert.equal(await menu().count(),0);
    await page.keyboard.press('Escape');
    await page.evaluate(()=>{const video=currentVideo();showContextMenu({kind:'video',item:{...video,missing:true},element:trim},trim);});
    assert.equal(await menu().getByRole('menuitem',{name:/Open \/ review source/}).getAttribute('aria-disabled'),'true');await page.keyboard.press('Escape');
    // Menu clamps and scrolls even at the bottom-right corner and larger UI scale.
    await page.evaluate(()=>{desktopPreviewScale=1.5;applyDesktopScale();showContextMenu({kind:'clip',item:activeItem(),element:trim},trim,{clientX:innerWidth-1,clientY:innerHeight-1});});
    const box=await menu().boundingBox(),viewport=await page.evaluate(()=>({width:document.documentElement.clientWidth,height:document.documentElement.clientHeight}));
    assert(box.x>=0 && box.y>=0 && box.x+box.width<=viewport.width+1 && box.y+box.height<=viewport.height+1);
    await page.keyboard.press('End');assert.equal(await menu().getByRole('menuitem').last().evaluate(element=>element===document.activeElement),true);await page.keyboard.press('Escape');
    if(desktop){
      await desktop.evaluate(({shell})=>{global.contextOriginalReveal=shell.showItemInFolder;shell.showItemInFolder=value=>{global.contextRevealedPath=value;};});
      try{
        await page.locator('#trim .trim-window.active').click({button:'right'});await action('Reveal in Explorer').click();
        await page.waitForFunction(()=>!contextMenuState);
        await new Promise(resolve=>setTimeout(resolve,200));
        assert.match(await desktop.evaluate(()=>global.contextRevealedPath),/Capture 01\.mp4$/);
      }finally{await desktop.evaluate(({shell})=>{shell.showItemInFolder=global.contextOriginalReveal;});}
    }
    await page.evaluate(()=>{desktopPreviewScale=1;applyDesktopScale();setWorkspace('projects');});
    await page.locator('[data-final-render-id]').first().click({button:'right'});assert.equal(await action('Copy file path').count(),1);await page.keyboard.press('Escape');
    await page.locator('[data-project-id]').first().click({button:'right'});await action('Project settings').click();await page.locator('#projectName').waitFor({state:'visible'});
    await page.evaluate(()=>setWorkspace('settings'));
    assert.equal(await page.locator('[data-shortcut]').count(),72);
    assert.equal(await page.evaluate(async()=> (await fetch('/api/final-renders/1/publishing')).status),404);
    await page.evaluate(()=>setWorkspace('review'));
    const triggers=await page.locator('[data-context-preview]').count();await page.waitForTimeout(300);assert.equal(await page.locator('[data-context-preview]').count(),triggers);assert.equal(triggers,1);
    await page.locator('#mediaModeClips').click();
    const search = page.locator('#videoSearch');
    const tagFilter = page.locator('#reviewTagFilter');
    const clipChecks = page.locator('#videoList .review-clip-checkbox');
    await search.fill('  CAPTURE  01.MP4  ');
    await tagFilter.selectOption('kill');
    const filtered = await page.evaluate(()=>virtualListItems.get(videoList).map(clip=>({id:clip.id,tags:clip.tags,source:fileName(clip.source)})));
    assert(filtered.length >= 3);
    assert(filtered.every(clip=>clip.source==='Capture 01.mp4' && clip.tags.split(',').some(tag=>tag.trim()==='kill')));
    assert.equal(await page.locator('#detectLibrary').isVisible(),false);
    const activeBefore = await page.evaluate(()=>activeId);
    await clipChecks.first().click();
    await clipChecks.nth(2).click({modifiers:['Shift']});
    assert.deepEqual(await page.evaluate(()=>[...exportSelection]),filtered.slice(0,3).map(clip=>clip.id));
    assert.equal(await page.evaluate(()=>activeId),activeBefore);
    await page.locator('#selectFilteredReviewClips').click();
    assert.equal(await page.locator('#reviewClipSelectionCount').textContent(),`${filtered.length} selected`);
    await search.fill('no matching clips anywhere');
    assert.equal(await page.locator('#selectFilteredReviewClips').isDisabled(),true);
    assert.equal(await page.locator('#reviewClipSelectionCount').textContent(),`${filtered.length} selected`);
    await page.locator('#clearReviewClipSelection').click();
    assert.equal(await page.locator('#reviewClipSelectionCount').textContent(),'0 selected');
    await search.fill('');
    await page.locator('#mediaModeVideos').click();
    assert.equal(await tagFilter.isVisible(),false);
    assert.equal(await page.locator('#detectLibrary').isVisible(),true);
    await page.evaluate(()=>{setWorkspace('settings');settingsCategory='matches';renderSettingsView();});
    await page.locator('#settingMatchEnabled').uncheck();
    const matchRequests = [];
    const trackMatches = request=>{if(new URL(request.url()).pathname.startsWith('/api/matches'))matchRequests.push(request.url());};
    page.on('request',trackMatches);
    await page.locator('#saveGlobalSettings').click();
    await page.waitForFunction(()=>appSettings.blockfront_match_enabled===false);
    await page.getByText('Settings saved',{exact:true}).waitFor();
    assert.equal(await page.locator('#settingMatchSource').isVisible(),false);
    await page.evaluate(()=>setWorkspace('export'));
    assert.equal(await page.locator('#exportMapFilter').isVisible(),false);
    assert.equal(await page.locator('.export-header').getByText('Map',{exact:true}).count(),0);
    await page.evaluate(()=>setWorkspace('review'));
    assert.equal(await page.locator('#videoMatchPanel').isVisible(),false);
    await page.locator('#videoList .video-row').first().click({button:'right'});
    assert.equal(await action('Match association').count(),0);
    await page.keyboard.press('Escape');
    assert.deepEqual(matchRequests,[]);
    page.off('request',trackMatches);
    await page.evaluate(()=>{setWorkspace('settings');settingsCategory='matches';renderSettingsView();});
    await page.locator('#settingMatchEnabled').check();
    await page.locator('#saveGlobalSettings').click();
    await page.waitForFunction(()=>appSettings.blockfront_match_enabled===true);
    await page.getByText('Settings saved',{exact:true}).waitFor();
    await page.evaluate(()=>setWorkspace('review'));
    assert.equal(await page.locator('#videoMatchPanel').isVisible(),true);
    assert.deepEqual(errors,[]);
    await page.locator('#trim .trim-window.active').first().click({button:'right'});
    await page.screenshot({path:'work/ui-context-proof.png'});await page.screenshot({path:'work/ui-acceptance/context.png'});
    console.log('Context menus passed: target preservation, keyboard/Space, batch counts, duplicate/event clips, delete cancellation, native text menus, viewport clamp, final renders, publishing removed.');
  }catch(error){
    console.error(await page.evaluate(()=>({project:activeProjectId,projects:projects.map(p=>({id:p.id,count:p.video_count})),videos:videos.length,menu:typeof showContextMenu,workspace:desktopWorkspace})).catch(()=>({})),errors);
    await page.screenshot({path:'work/ui-acceptance/context-failure.png'}).catch(()=>{});throw error;
  }finally{if(desktop)await desktop.close();if(browser)await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
