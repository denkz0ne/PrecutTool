/* One normalized preference object shared by preview and timeline interactions. */
const navigationDefaults={preview_click_play_pause:true,preview_keyboard_frame_repeat_enabled:true,preview_keyboard_frame_interval_ms:100,timeline_wheel_zoom_enabled:true,timeline_wheel_zoom_sensitivity:.002,timeline_wheel_zoom_inverted:false,timeline_button_zoom_factor:1.5,timeline_ruler_min_tick_spacing:80,timeline_follow_paused_playhead:true};
const navigationRanges={preview_keyboard_frame_interval_ms:[20,2000],timeline_wheel_zoom_sensitivity:[.0002,.01],timeline_button_zoom_factor:[1.05,4],timeline_ruler_min_tick_spacing:[30,240]};
const navigationLabels={preview_click_play_pause:'Left click plays / pauses',preview_keyboard_frame_repeat_enabled:'Hold frame shortcut to repeat',preview_keyboard_frame_interval_ms:'Keyboard frame interval (ms)',timeline_wheel_zoom_enabled:'Mouse wheel zoom',timeline_wheel_zoom_sensitivity:'Wheel zoom sensitivity (× default)',timeline_wheel_zoom_inverted:'Invert wheel zoom',timeline_button_zoom_factor:'Zoom button factor',timeline_ruler_min_tick_spacing:'Minimum ruler tick spacing (pixels)',timeline_follow_paused_playhead:'Follow off-screen playhead while paused'};
let navigationPreferences={...navigationDefaults};
if(typeof settingsCategories!=='undefined' && !settingsCategories.some(([key])=>key==='navigation'))settingsCategories.push(['navigation','Preview & timeline']);
if(typeof filterSettingsCategories==='function'){
  const categoriesBeforeNavigation=filterSettingsCategories;
  filterSettingsCategories=function(...args){
    const result=categoriesBeforeNavigation(...args);
    const query=settingsSearch.value.trim().toLowerCase();
    const keywords=`Preview timeline ${Object.values(navigationLabels).join(' ')} mouse keyboard hold repeat frames ruler zoom sensitivity direction paused playhead`;
    for(const button of document.querySelectorAll('[data-settings-category="navigation"]'))button.hidden=Boolean(query)&&!keywords.toLowerCase().includes(query);
    return result;
  };
  settingsSearch.oninput=filterSettingsCategories;
}
function syncNavigationSettingsCategory(){
  const section=document.getElementById('navigationSettings');if(!section)return;
  const active=typeof settingsCategory==='undefined' || settingsCategory==='navigation';
  section.dataset.category='navigation';section.hidden=!active;section.classList.toggle('category-hidden',!active);
  if(active)for(const id of ['saveGlobalSettings','revertGlobalSettings']){
    const button=document.getElementById(id);if(button){button.hidden=true;button.dataset.navigationHidden='1';}
  }
}
function navigationValues(){return {...navigationPreferences};}
function applyNavigationPreferences(values){
  if(typeof stopNavigationHolds==='function')stopNavigationHolds();
  const normalized={...navigationDefaults};
  for(const [key,defaultValue] of Object.entries(navigationDefaults)){
    const value=values?.[key],range=navigationRanges[key];
    if(typeof defaultValue==='boolean' && typeof value==='boolean')normalized[key]=value;
    else if(range && typeof value==='number' && Number.isFinite(value) && value>=range[0] && value<=range[1] && (!Number.isInteger(defaultValue) || Number.isInteger(value)))normalized[key]=value;
  }
  navigationPreferences=normalized;
  if(typeof appSettings!=='undefined')appSettings.navigation_preferences={...normalized};
  if(typeof renderTimeline==='function')renderTimeline();
}
function renderNavigationSettings(){
  if(!settingsView)return;
  if(document.getElementById('navigationSettings')){syncNavigationSettingsCategory();return;}
  const section=document.createElement('section');section.id='navigationSettings';section.className='settings-section';section.dataset.category='navigation';
  section.innerHTML='<h3>Preview & timeline</h3><p class="panel-subtitle">Drag the picture to zoom up to 8×. Drag a zoomed picture to pan, and right-click to reset. Frame shortcuts use source FPS.</p>';
  for(const [key,label] of Object.entries(navigationLabels)){
    const row=document.createElement('label');row.className='settings-row';const text=document.createElement('span');text.textContent=label;const value=navigationPreferences[key];
    const input=document.createElement('input');input.id=`navigation_${key}`;input.dataset.navigationKey=key;
    if(typeof value==='boolean'){input.type='checkbox';input.checked=value;}
    else{input.type='number';const multiplier=key==='timeline_wheel_zoom_sensitivity'?.002:1;const [min,max]=navigationRanges[key].map(bound=>bound/multiplier);input.min=min;input.max=max;input.step=key==='timeline_wheel_zoom_sensitivity'?'.1':key==='timeline_button_zoom_factor'?'.05':'1';input.value=value/multiplier;input.title=`Supported range: ${min}–${max}`;}
    row.append(text,input);section.append(row);
  }
  const actions=document.createElement('div');actions.className='actions';actions.innerHTML='<button type="button" id="saveNavigationSettings">Save preview & timeline</button><button type="button" id="resetNavigationSettings">Reset defaults</button><span id="navigationSettingsStatus" role="status" class="statusline"></span>';section.append(actions);settingsView.append(section);
  section.querySelector('#saveNavigationSettings').onclick=()=>saveNavigationSettings(false);
  section.querySelector('#resetNavigationSettings').onclick=()=>saveNavigationSettings(true);
  syncNavigationSettingsCategory();
}
async function saveNavigationSettings(reset){
  const section=document.getElementById('navigationSettings'),status=section.querySelector('#navigationSettingsStatus');
  const values={};
  if(!reset)for(const input of section.querySelectorAll('[data-navigation-key]')){
    if(!input.checkValidity()){input.reportValidity();status.textContent='Enter a value within the supported range.';return;}
    values[input.dataset.navigationKey]=input.type==='checkbox'?input.checked:Number(input.value)*(input.dataset.navigationKey==='timeline_wheel_zoom_sensitivity'?.002:1);
  }
  const buttons=section.querySelectorAll('button');buttons.forEach(button=>button.disabled=true);
  try{
    const response=await fetch('/api/navigation-preferences',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(reset?{reset:true}:{preferences:values})});const payload=await response.json();
    if(!response.ok)throw new Error(payload.detail || 'Could not save navigation settings.');
    applyNavigationPreferences(payload.preferences);
    for(const input of section.querySelectorAll('[data-navigation-key]')){const value=navigationPreferences[input.dataset.navigationKey];if(input.type==='checkbox')input.checked=value;else input.value=input.dataset.navigationKey==='timeline_wheel_zoom_sensitivity'?value/.002:value;}
    status.textContent=reset?'Preview & timeline defaults restored.':'Preview & timeline settings saved.';
  }catch(error){status.textContent=error.message;}finally{buttons.forEach(button=>button.disabled=false);}
}
const settingsBeforeNavigation=renderSettingsView;
renderSettingsView=function(...args){
  for(const button of document.querySelectorAll('[data-navigation-hidden]')){button.hidden=false;delete button.dataset.navigationHidden;}
  const result=settingsBeforeNavigation(...args);renderNavigationSettings();
  if(typeof filterSettingsCategories==='function')filterSettingsCategories();
  return result;
};
fetch('/api/navigation-preferences').then(async response=>{if(!response.ok)throw new Error('Could not load navigation settings.');const payload=await response.json();applyNavigationPreferences(payload.preferences);const section=document.getElementById('navigationSettings');if(section&&!section.contains(document.activeElement)){section.remove();renderNavigationSettings();}}).catch(error=>{const status=document.getElementById('navigationSettingsStatus');if(status)status.textContent=error.message;});
