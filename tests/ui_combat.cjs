const assert=require('node:assert/strict');const path=require('node:path');const {chromium,_electron}=require('playwright');
(async()=>{let browser,desktop,page;try{
 if(process.argv[2]==='--exe'){desktop=await _electron.launch({executablePath:path.resolve(process.argv[3]),env:{...process.env,PRECUTTOOL_USER_DATA:path.resolve(process.argv[5]),PRECUTTOOL_SKIP_LEGACY_IMPORT_PROMPT:'1'},timeout:90000});page=await desktop.firstWindow();}
 else{browser=await chromium.launch({channel:process.env.PRECUTTOOL_TEST_BROWSER==='chromium'?undefined:'chrome',headless:true});page=await browser.newPage({viewport:{width:1600,height:950}});await page.goto(process.argv[2]||'http://127.0.0.1:58756/');}
 const errors=[];page.on('pageerror',e=>errors.push(e.message));await page.waitForFunction(()=>typeof desktopContextReady!=='undefined'&&desktopContextReady&&!desktopRestoring&&videos.length>=3);
 await page.evaluate(async()=>{const data=await (await fetch('/api/combat/settings')).json();await fetch('/api/combat/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({settings:data.defaults})});});
 await page.evaluate(async()=>{projectSelector.value='1';await projectSelector.onchange();setWorkspace('review');selectVideo(projectVideos()[0].source);});
 assert.equal(await page.locator('#combatReview').count(),1,'combat review unavailable');
 await page.evaluate(()=>{setWorkspace('settings');settingsCategory='combat';renderSettingsView();});await page.waitForSelector('#combatEnabled');
 await page.locator('#combatEnabled').check();await page.locator('#saveCombatSettings').click();await page.waitForFunction(()=>document.getElementById('combatSettingsStatus').textContent.includes('saved'));
 await page.evaluate(()=>{settingsCategory='appearance';renderSettingsView();});assert(await page.locator('#saveGlobalSettings').isVisible());assert(await page.locator('#revertGlobalSettings').isVisible());
 await page.evaluate(()=>setWorkspace('review'));await page.locator('#combatReview summary').click();await page.waitForSelector('#combatAnchor');
 assert.equal(await page.locator('#combatResponseValue').textContent(),'');
 await page.waitForFunction(()=>document.getElementById('combatEvent').options.length>1);await page.locator('#combatEvent').selectOption({index:1});const previousEvent=await page.locator('#combatEvent').inputValue();
 await page.evaluate(()=>selectVideo(projectVideos()[1].source));await page.waitForFunction(()=>document.getElementById('combatEvent').options.length>1);assert.equal(await page.locator('#combatEvent').inputValue(),'');assert.notEqual(await page.locator('#combatEvent option').nth(1).getAttribute('value'),previousEvent);
 await page.waitForFunction(()=>player.readyState>=1);await page.evaluate(()=>{player.pause();player.currentTime=13;});await page.waitForFunction(()=>!player.seeking&&Math.abs(player.currentTime-13)<.02);
 await page.locator('#combatSeedButton').click();const rect=await page.locator('#combatSeedLayer').boundingBox();assert(rect&&rect.width>0);
 await page.mouse.move(rect.x+rect.width*.42,rect.y+rect.height*.42);await page.mouse.down();await page.mouse.move(rect.x+rect.width*.55,rect.y+rect.height*.65);await page.mouse.up();assert(await page.evaluate(()=>combatSeed?.confirmed));assert(await page.evaluate(()=>player.paused));
 await page.keyboard.press('Space');assert(await page.evaluate(()=>player.paused));
 await page.locator('#combatCancelSeed').click();assert.equal(await page.locator('#combatSeedLayer').count(),0);
 await page.locator('#combatVictim').fill('SyntheticVictim');await page.locator('#combatFirstVisible').fill('10');await page.locator('#combatFirstShot').fill('10.25');
 await page.locator('#combatAnchor').fill(String(await page.evaluate(()=>combatSeed.time_seconds)));
 await page.locator('#startCombatAnalysis').click();await page.waitForFunction(()=>document.getElementById('combatStatus').textContent.length>0);
 await page.waitForFunction(()=>combatCurrentJob&&['completed','failed'].includes(combatCurrentJob.state),null,{timeout:30000});assert.equal(await page.evaluate(()=>combatCurrentJob.state),'completed');
 assert.equal(await page.locator('#combatResponseValue').textContent(),'');
 await page.locator('#combatFirstVisible').fill('10');await page.locator('#combatFirstShot').fill('10.25');await page.locator('#combatVictim').fill('SyntheticVictim');await page.locator('#combatAccept').click();await page.waitForFunction(()=>combatCurrentJob.review.state==='accepted');assert.match(await page.locator('#combatResponseValue').textContent(),/^250 ms/);
 await page.locator('#combatFirstVisible').fill('');await page.locator('#combatAccept').click();await page.waitForFunction(()=>combatCurrentJob.review.corrections.first_visible_seconds===null);assert.equal(await page.locator('#combatResponseValue').textContent(),'');
 await page.locator('#combatReject').click();await page.waitForFunction(()=>combatCurrentJob.review.state==='rejected');assert(await page.locator('#combatTrackOverlay').isHidden());
 const oldJob=await page.evaluate(()=>combatCurrentJob.id);await page.evaluate(()=>selectVideo(projectVideos()[0].source));await page.waitForTimeout(100);assert.equal(await page.locator(`#combatJobList option[value="${oldJob}"]`).count(),0);
 assert.deepEqual(errors,[]);console.log('Combat opt-in UI, seed gesture isolation, empty unknown metrics PASS');
}catch(error){if(page){console.error(await page.evaluate(()=>({source:currentVideo()?.id,current:combatCurrentJob,status:document.getElementById('combatStatus').textContent,open:combatReview.open,seed:combatSeed,jobs:combatJobs.map(j=>({id:j.id,video:j.video_id,state:j.state}))})));}throw error;}finally{if(desktop)await desktop.close();if(browser)await browser.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
