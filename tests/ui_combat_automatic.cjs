const assert=require('node:assert/strict');
const {chromium}=require('playwright');
(async()=>{
 const browser=await chromium.launch({channel:process.env.PRECUTTOOL_TEST_BROWSER==='chromium'?undefined:'chrome',headless:true});
 const page=await browser.newPage({viewport:{width:1600,height:1000}});const errors=[];page.on('pageerror',e=>errors.push(e.message));
 let setupCalls=0,setupState='idle',job=null,submitted=null,reviewBody=null,delaySubmit=false;
 const reply=(route,value)=>route.fulfill({json:value});
 await page.route('**/api/combat/setup',route=>{if(route.request().method()==='POST'){setupCalls++;setupState='completed';}return reply(route,{state:setupState,progress:setupState==='completed'?1:0,phase:'Synthetic setup status',error:''});});
 await page.route('**/api/combat/jobs',async route=>{
  if(route.request().method()==='GET')return reply(route,{jobs:job?[job]:[]});
  submitted=route.request().postDataJSON();if(delaySubmit)await new Promise(resolve=>setTimeout(resolve,250));
  job={id:'synthetic-auto',video_id:submitted.video_id,state:'completed',progress:1,request:submitted,stale:false,result:{first_visible_seconds:10,first_shot_seconds:10.25,victim_name:'SupportedFixture',victim_association:'supported',target_association_confident:true,visibility_transition_confirmed:true,metrics:{visual_response_to_shot:{seconds:.25,basis:'corroborated_evidence',confidence:'supported'}},track:[]},review:{state:'proposed',corrections:{}}};return reply(route,job);
 });
 await page.route('**/api/combat/jobs/synthetic-auto/review',route=>{reviewBody=route.request().postDataJSON();job.review={state:reviewBody.state,corrections:{...job.review.corrections,...reviewBody.corrections},metrics:reviewBody.corrections.first_visible_seconds===null?{}:job.result.metrics};return reply(route,job);});
 try{
  await page.goto(process.argv[2]||'http://127.0.0.1:58770/');await page.waitForFunction(()=>typeof desktopContextReady!=='undefined'&&desktopContextReady&&!desktopRestoring&&videos.length>=3);
  await page.evaluate(async()=>{projectSelector.value='1';await projectSelector.onchange();setWorkspace('review');selectVideo(projectVideos()[0].source);setWorkspace('settings');settingsCategory='combat';renderSettingsView();});
  await page.waitForSelector('#combatBackend');assert.equal(setupCalls,0,'setup must remain explicit');assert.equal(await page.locator('#combatCandidate').inputValue(),'0.8','candidate threshold must be editable');
  await page.locator('#combatPlayer').fill('OwnerFixture');await page.locator('#combatCalibrated').check();await page.locator('#combatHudPreset').click();assert.equal(await page.locator('#combatAmmoRoi').inputValue(),'0.89,0.96,0.09,0.035');assert.equal(await page.locator('#combatCalibrated').isChecked(),false);assert.equal(await page.locator('#combatPlayer').inputValue(),'OwnerFixture');
  await page.locator('#combatEnabled').check();await page.locator('#combatAuto').uncheck();await page.locator('#combatBackend').selectOption('sam2');assert.equal(await page.locator('#combatCache').inputValue(),'512');await page.locator('#combatCandidate').fill('0.82');
  await page.locator('#combatDevice').selectOption('cpu');await page.locator('#combatQuality').selectOption('fast');await page.locator('#combatPlayer').fill('OwnerFixture');await page.locator('#combatAliases').fill('AlternateFixture');await page.locator('#combatFeedRoi').fill('.6,.03,.35,.22');await page.locator('#combatCalibrated').check();
  await page.locator('#saveCombatSettings').click();await page.waitForFunction(()=>document.getElementById('combatSettingsStatus').textContent.includes('saved'));assert.equal((await page.request.get(new URL('/api/combat/settings',page.url()).href)).ok(),true);
  await page.locator('#combatSetupStart').click();await page.waitForFunction(()=>document.getElementById('combatSetupStatus').textContent.includes('completed'));assert.equal(setupCalls,1);
  await page.evaluate(()=>setWorkspace('review'));await page.locator('#combatReview summary').click();await page.locator('#combatAnchor').fill('10.5');await page.locator('#startCombatAnalysis').click();await page.waitForFunction(()=>combatCurrentJob?.id==='synthetic-auto');
  assert.equal(submitted.seed,null,'SAM2 must support automatic seed');assert.equal(await page.locator('#combatVictim').inputValue(),'SupportedFixture');assert.equal(await page.locator('#combatFirstShot').inputValue(),'10.25');assert.match(await page.locator('#combatResponseValue').textContent(),/^250 ms.*proposal/);
  await page.locator('#combatAccept').click();await page.waitForFunction(()=>combatCurrentJob.review.state==='accepted');assert.deepEqual(reviewBody.corrections,{});
  await page.locator('#combatFirstVisible').fill('');await page.locator('#combatAccept').click();await page.waitForFunction(()=>combatCurrentJob.review.corrections.first_visible_seconds===null);assert.deepEqual(reviewBody.corrections,{first_visible_seconds:null});assert.equal(await page.locator('#combatResponseValue').textContent(),'');
  delaySubmit=true;await page.locator('#startCombatAnalysis').click();await page.evaluate(()=>selectVideo(projectVideos()[1].source));await page.waitForTimeout(400);assert.equal(await page.evaluate(()=>combatCurrentJob),null,'late source response must be ignored');
  assert.deepEqual(errors,[]);console.log('Automatic settings, explicit setup, optional seed, proposals/manual unknown and source guards PASS');
 }finally{try{const response=await page.request.get(new URL('/api/combat/settings',page.url()).href);const settings=await response.json();await page.request.post(new URL('/api/combat/settings',page.url()).href,{data:{settings:settings.defaults}});}finally{await browser.close();}}
})().catch(error=>{console.error(error);process.exitCode=1;});
