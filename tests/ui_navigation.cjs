const assert=require('node:assert/strict');
const path=require('node:path');
const fs=require('node:fs');
const {chromium,_electron}=require('playwright');
(async()=>{
  let browser,desktop,page;
  if(process.argv[2]==='--exe'){
    desktop=await _electron.launch({executablePath:path.resolve(process.argv[3]),env:{...process.env,PRECUTTOOL_USER_DATA:path.resolve(process.argv[5]),PRECUTTOOL_SKIP_LEGACY_IMPORT_PROMPT:'1'},timeout:90000});page=await desktop.firstWindow();
    await page.waitForURL(/http:\/\/127\.0\.0\.1:\d+\//);await page.clock.install();await page.reload();
  }else{browser=await chromium.launch({...(process.env.PRECUTTOOL_TEST_BROWSER==='chromium'?{}:{channel:'chrome'}),headless:true});page=await browser.newPage({viewport:{width:1600,height:950}});await page.clock.install();await page.goto(process.argv[2] || 'http://127.0.0.1:58748/');}
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  const setTime=async time=>{await page.evaluate(t=>{player.pause();player.currentTime=t;renderTimeline();},time);await page.waitForFunction(()=>!player.seeking);};
  const decodeSource=async()=>{await page.waitForFunction(()=>player.readyState>=1);await setTime(9);await setTime(10);await page.waitForFunction(()=>player.readyState>=2);};
  const time=()=>page.evaluate(()=>player.currentTime);
  const near=(actual,expected,frames=0.3)=>assert(Math.abs(actual-expected)<=frames/120,`${actual} != ${expected}`);
  try{
    await page.waitForFunction(()=>typeof videos!=='undefined'&&typeof timelineViewport!=='undefined'&&typeof desktopContextReady!=='undefined'&&desktopContextReady&&!desktopRestoring&&videos.length>=3);
    await page.evaluate(async()=>{projectSelector.value='1';await projectSelector.onchange();setWorkspace('review');selectVideo(projectVideos()[0].source);});
    await decodeSource();
    const original=await page.evaluate(()=>items.map(c=>({id:c.id,start:c.start,end:c.end,status:c.status,notes:c.notes,tags:c.tags})));
    await setTime(10);await page.locator('#player').click();await page.waitForFunction(()=>!player.paused);
    await page.locator('#player').click();
    await page.waitForFunction(()=>player.paused);
    await setTime(10);
    const rect=await page.locator('#previewPicture').boundingBox();
    const point=(x,y)=>[rect.x+rect.width*x,rect.y+rect.height*y];
    const drag=async(x1,y1,x2,y2)=>{
      await page.mouse.move(...point(x1,y1));await page.mouse.down();
      await page.mouse.move(...point(x2,y2),{steps:5});await page.mouse.up();
    };
    await page.mouse.move(...point(.30,.35));await page.mouse.down();
    await page.mouse.move(...point(.34,.42),{steps:4});
    const selection=await page.locator('#previewSelection').boundingBox();
    assert(Math.abs(selection.width/rect.width-.04)<.01);
    assert(Math.abs(selection.height/rect.height-.07)<.01);
    await page.mouse.up();
    assert.equal(await page.evaluate(()=>previewZoom.scale),8);
    near(await time(),10);
    const center=await page.evaluate(()=>previewZoom.x);
    await page.evaluate(()=>manualTogglePlay());
    await page.waitForFunction(()=>!player.paused);
    await drag(.50,.50,.70,.50);
    assert(await page.evaluate(()=>!player.paused && previewZoom.scale===8));
    assert(await page.evaluate(x=>previewZoom.x<x,center));
    await page.evaluate(()=>player.pause());
    await setTime(10);
    await page.mouse.click(...point(.50,.50),{button:'right'});
    assert.equal(await page.evaluate(()=>previewZoom.scale),1);
    assert.equal(await page.getByRole('menu').count(),0);
    near(await time(),10);
    await page.clock.pauseAt(await page.evaluate(()=>Date.now()+100));
    await setTime(10);await page.locator('#player').focus();await page.keyboard.press('w');near(await time(),10+1/120);
    await setTime(10.006);await page.keyboard.press('w');near(await time(),10+1/120);
    await setTime(10+1/120);
    await page.keyboard.down('q');await page.clock.runFor(350);await page.keyboard.up('q');near(await time(),10-3/120);
    const released=await time();await page.clock.runFor(200);near(await time(),released);
    await page.keyboard.down('w');await page.clock.runFor(150);await page.keyboard.press('Escape');const stopped=await time();await page.clock.runFor(250);near(await time(),stopped);await page.keyboard.up('w');
    await page.locator('[data-context-preview]').click();const menuTime=await time();await page.keyboard.press('w');await page.clock.runFor(250);near(await time(),menuTime);await page.keyboard.press('Escape');
    await page.locator('#player').focus();await page.keyboard.down('w');await page.evaluate(()=>window.dispatchEvent(new Event('blur')));const blurTime=await time();await page.clock.runFor(250);near(await time(),blurTime);await page.keyboard.up('w');
    await page.mouse.move(rect.x+rect.width/2,rect.y+rect.height/2);await page.mouse.down();
    await page.evaluate(()=>previewPicture.dispatchEvent(new PointerEvent('pointercancel',{pointerId:previewGesture.id})));const cancelTime=await time();await page.clock.runFor(650);await page.mouse.up();near(await time(),cancelTime);assert(await page.evaluate(()=>player.paused));
    await page.locator('#player').focus();await page.keyboard.down('w');await page.evaluate(()=>setWorkspace('settings'));const workspaceTime=await time();await page.clock.runFor(250);near(await time(),workspaceTime);await page.keyboard.up('w');await page.evaluate(()=>setWorkspace('review'));
    await page.clock.resume();
    assert.deepEqual(await page.evaluate(()=>items.map(c=>({id:c.id,start:c.start,end:c.end,status:c.status,notes:c.notes,tags:c.tags}))),original);
    await page.locator('#notes').fill('Keep local text');await page.locator('#notes').focus();await page.keyboard.press('w');assert.equal(await page.locator('#notes').inputValue(),'Keep local textw');near(await time(),workspaceTime);
    await page.locator('#player').click();assert.equal(await page.evaluate(()=>document.activeElement.id),'player');await page.locator('#player').click();await setTime(workspaceTime);
    await page.locator('#timelineZoomIn').click();assert(await page.evaluate(()=>timelineZoom>1));
    const timeline=await page.locator('#timelineViewport').boundingBox();const x=timeline.x+timeline.width*.7,y=timeline.y+30;
    const before=await page.evaluate(x=>rangeTime({clientX:x}),x);await page.mouse.move(x,y);await page.mouse.wheel(0,-250);
    const after=await page.evaluate(x=>rangeTime({clientX:x}),x);assert(Math.abs(before-after)<0.1);
    await page.locator('#timelineFit').click();await page.evaluate(()=>player.play());await page.waitForFunction(()=>!player.paused);
    const playingBefore=await page.evaluate(x=>rangeTime({clientX:x}),x);await page.mouse.move(x,y);await page.mouse.wheel(0,-300);await page.waitForTimeout(350);
    const playingAfter=await page.evaluate(x=>rangeTime({clientX:x}),x);assert(Math.abs(playingBefore-playingAfter)<.1);await page.evaluate(()=>player.pause());
    const ruler=await page.locator('#timeRuler').boundingBox(),strip=await page.locator('.frame-strip').boundingBox();assert(ruler.y+ruler.height<=strip.y+1);
    await page.locator('#timelineFit').click();assert.equal(await page.evaluate(()=>timelineZoom),1);assert.equal(await page.evaluate(()=>timelineViewport.scrollLeft),0);
    await page.locator('#timelineZoomIn').click();await page.locator('#timelineZoomIn').click();
    const handlePan=await page.evaluate(()=>{const before=timelineViewport.scrollLeft,time=player.currentTime;activeHandle='end';player.currentTime=durationLimit();renderTimeline();const after=timelineViewport.scrollLeft;activeHandle=null;player.currentTime=time;renderTimeline();return{before,after};});assert.equal(handlePan.before,handlePan.after);
    await page.locator('#selectNewRange').click();
    const view=await page.locator('#timelineViewport').boundingBox(),left=view.x+view.width*.25,right=view.x+view.width*.65;
    const expected=await page.evaluate(({left,right})=>[rangeTime({clientX:left}),rangeTime({clientX:right})],{left,right});
    await page.mouse.move(left,view.y+40);await page.mouse.down();await page.mouse.move(right,view.y+40,{steps:4});await page.mouse.up();
    const actual=await page.evaluate(()=>[workStart,workEnd]);assert(Math.abs(actual[0]-expected[0])<.01&&Math.abs(actual[1]-expected[1])<.01);await page.locator('#cancelRange').click();
    const withoutNotes=rows=>rows.map(({notes,...row})=>row);
    assert.deepEqual(withoutNotes(await page.evaluate(()=>items.map(c=>({id:c.id,start:c.start,end:c.end,status:c.status,notes:c.notes,tags:c.tags})))),withoutNotes(original));
    assert.equal(await page.locator('#notes').inputValue(),'Keep local textw');
    const sources=await page.evaluate(()=>projectVideos().map(v=>({source:v.source,fps:v.fps})));
    await page.locator('#timelineFit').click();
    for(const source of sources){
      await page.evaluate(source=>selectVideo(source),source.source);await decodeSource();
      assert.equal(await page.evaluate(()=>timelineZoom),1);
      await setTime(10);await page.locator('#player').focus();await page.keyboard.press('w');assert(Math.abs(await time()-(10+1/source.fps))<.00001);
      await setTime(0);await page.keyboard.press('q');assert.equal(await time(),0);
    }
    const short=await page.evaluate(()=>{const video=currentVideo(),duration=video.duration;try{video.duration=.5;fitTimeline();const rect=trim.getBoundingClientRect();return{end:percent(.5),middle:rangeTime({clientX:rect.left+rect.width/2})};}finally{video.duration=duration;fitTimeline();}});
    assert.equal(short.end,'100%');assert(Math.abs(short.middle-.25)<.00001);
    await page.locator('#player').focus();await page.keyboard.down('w');await page.evaluate(source=>selectVideo(source),sources[0].source);assert(await page.evaluate(()=>frameKeyHold===null));await decodeSource();
    const changedSourceTime=await time();await page.waitForTimeout(250);assert.equal(await time(),changedSourceTime);await page.keyboard.up('w');
    const frameBinding=await page.evaluate(()=>shortcutValues().frameRight);
    const bind=async chord=>page.evaluate(async chord=>{const response=await fetch('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({settings:{keyboard_shortcuts:{frameRight:chord}}})});if(!response.ok)throw new Error(await response.text());appSettings=await response.json();},chord);
    await bind('KeyJ');await setTime(10);await page.keyboard.press('w');near(await time(),10);await page.keyboard.press('j');near(await time(),10+1/120);await bind(frameBinding);
    for(const scale of [.8,1,1.5]){
      await page.evaluate(scale=>{desktopPreviewScale=scale;applyDesktopScale();fitTimeline();},scale);
      await page.waitForFunction(()=>Math.abs(trim.getBoundingClientRect().width-timelineViewport.clientWidth*timelineZoom)<1);
      const box=await page.locator('#timelineViewport').boundingBox(),anchor=box.x+box.width*.6;
      const before=await page.evaluate(x=>rangeTime({clientX:x}),anchor);await page.mouse.move(anchor,box.y+30);await page.mouse.wheel(0,-200);
      const after=await page.evaluate(x=>rangeTime({clientX:x}),anchor);assert(Math.abs(before-after)<.1);
    }
    await page.evaluate(()=>{desktopPreviewScale=1;applyDesktopScale();fitTimeline();zoomTimeline(4);});
    fs.mkdirSync('work/ui-acceptance',{recursive:true});await page.screenshot({path:'work/ui-acceptance/navigation.png'});
    assert.deepEqual(errors,[]);console.log('Navigation passed: preview selection, 8x cap, pan during playback, reset, Q/W repeat, timeline zoom and unchanged clip data.');
  }catch(error){
    console.error(await page.evaluate(()=>({workspace:desktopWorkspace,project:activeProjectId,video:currentVideo()?.id,sourceMissing:currentVideo()?.missing,ready:player.readyState,network:player.networkState,error:player.error?.message,classes:app.className,contextReady:desktopContextReady,restoring:desktopRestoring})).catch(()=>({})),errors);
    fs.mkdirSync('work/ui-acceptance',{recursive:true});await page.screenshot({path:'work/ui-acceptance/navigation-failure.png'}).catch(()=>{});throw error;
  }finally{if(desktop)await desktop.close();if(browser)await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
