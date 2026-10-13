const assert=require('node:assert/strict');
const path=require('node:path');
const {chromium,_electron}=require('playwright');
(async()=>{
 let browser,desktop,page;
 try{
  if(process.argv[2]==='--exe'){
   desktop=await _electron.launch({executablePath:path.resolve(process.argv[3]),env:{...process.env,PRECUTTOOL_USER_DATA:path.resolve(process.argv[5]),PRECUTTOOL_SKIP_LEGACY_IMPORT_PROMPT:'1'},timeout:90000});page=await desktop.firstWindow();
  }else{browser=await chromium.launch({channel:process.env.PRECUTTOOL_TEST_BROWSER==='chromium'?undefined:'chrome',headless:true});page=await browser.newPage({viewport:{width:1600,height:950}});await page.goto(process.argv[2]||'http://127.0.0.1:58756/');}
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.waitForFunction(()=>typeof desktopContextReady!=='undefined'&&desktopContextReady&&!desktopRestoring&&videos.length>=3);
  await page.evaluate(async()=>{projectSelector.value='1';await projectSelector.onchange();setWorkspace('review');selectVideo(projectVideos()[0].source);});
  assert.equal(await page.locator('#timelineBottomScroll').count(),1,'dedicated bottom scrollbar missing');
  const geometry=()=>page.evaluate(()=>{const b=e=>{const r=e.getBoundingClientRect();return {top:r.top,bottom:r.bottom,height:r.height,width:r.width};};return {strip:b(document.querySelector('.frame-strip')),scroll:b(document.getElementById('timelineBottomScroll')),table:b(document.querySelector('.review-clips')),lower:b(document.getElementById('reviewLowerPanel')),player:b(player),baseline:timelineThumbnailBaseline};});
  let initial=await geometry();assert(initial.scroll.top>=initial.table.bottom-1);assert(Math.abs(initial.strip.height-initial.baseline*1.1)<1);
  await page.locator('#timelineZoomIn').click();await page.locator('#timelineZoomIn').click();let zoomed=await geometry();assert(Math.abs(zoomed.strip.height-initial.strip.height)<.5);
  await page.evaluate(()=>{timelineViewport.scrollLeft=200;});await page.waitForTimeout(100);assert(Math.abs(await page.evaluate(()=>document.getElementById('timelineBottomScroll').scrollLeft-timelineViewport.scrollLeft))<1);
  await page.evaluate(()=>{document.getElementById('timelineBottomScroll').scrollLeft=300;});await page.waitForTimeout(100);assert(Math.abs(await page.evaluate(()=>timelineViewport.scrollLeft-300))<1);
  const split=await page.locator('#reviewPanelDivider').boundingBox();await page.mouse.move(split.x+split.width/2,split.y+split.height/2);await page.mouse.down();await page.mouse.move(split.x+split.width/2,split.y-60,{steps:5});await page.mouse.up();
  let enlarged=await geometry();assert(enlarged.lower.height>initial.lower.height+40);assert(Math.abs(enlarged.strip.height-initial.strip.height)<.5);
  await page.locator('#reviewPanelDivider').focus();await page.keyboard.press('ArrowDown');assert((await geometry()).lower.height<enlarged.lower.height);
  const saved=await page.evaluate(()=>desktopProfile.lowerPaneHeight);await page.reload();await page.waitForFunction(()=>typeof desktopContextReady!=='undefined'&&desktopContextReady&&!desktopRestoring);assert.equal(await page.evaluate(()=>desktopProfile.lowerPaneHeight),saved);
  for(const [w,h,scale] of [[1000,720,.8],[1600,950,1.5],[900,640,1]]){
   if(!desktop)await page.setViewportSize({width:w,height:h});await page.evaluate(s=>{appSettings.ui_scale=s;applyDesktopScale();setWorkspace('review');},scale);await page.waitForTimeout(150);const g=await geometry();assert(g.strip.height>15);assert(g.scroll.top>=g.table.bottom-1);assert(g.player.height>30);await page.locator('#timelineFit').click();const fit=await geometry();assert(Math.abs(g.strip.height-fit.strip.height)<.5);
  }
  await page.evaluate(()=>{desktopProfile.timelineThumbnailHeight=1000;desktopProfile.lowerPaneHeight=2000;applyDesktopScale();});
  if(!desktop)await page.setViewportSize({width:900,height:640});await page.evaluate(()=>{appSettings.ui_scale=1.5;applyDesktopScale();});await page.waitForTimeout(100);
  const clamped=await geometry();assert(clamped.player.height>30);assert(clamped.table.height>20);assert(clamped.scroll.bottom<=await page.evaluate(()=>innerHeight));
  await page.locator('#reviewPanelDivider').dblclick();assert.equal(await page.evaluate(()=>desktopProfile.lowerPaneHeight),undefined);
  await page.evaluate(()=>{setWorkspace('settings');settingsCategory='navigation';renderSettingsView();});
  await page.locator('#navigation_preview_keyboard_frame_interval_ms').fill('180');await page.locator('#saveNavigationSettings').click();await page.waitForFunction(()=>document.getElementById('navigationSettingsStatus').textContent.includes('saved'));
  await page.reload();await page.waitForFunction(()=>typeof navigationValues==='function'&&navigationValues().preview_keyboard_frame_interval_ms===180&&!desktopRestoring);
  await page.evaluate(()=>{setWorkspace('settings');settingsCategory='navigation';renderSettingsView();});assert.equal(await page.locator('#navigation_preview_keyboard_frame_interval_ms').inputValue(),'180');
  await page.locator('#resetNavigationSettings').click();await page.waitForFunction(()=>navigationValues().preview_keyboard_frame_interval_ms===100);
  assert.deepEqual(errors,[]);console.log('Panel layout: bottom scroll, 110% stable thumbs, resizing, persistence, scale PASS');
 }catch(e){if(page)await page.screenshot({path:'work/ui-acceptance/panel-layout-failure.png'}).catch(()=>{});throw e;}finally{if(desktop)await desktop.close();if(browser)await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
