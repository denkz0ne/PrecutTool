const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
function helper(name){
 const source=fs.readFileSync(path.join(__dirname,'../src/bf_highlight/review/static/combat-tools.js'),'utf8');
 const start=source.indexOf(`function ${name}(`);assert(start>=0,`${name} is implemented`);
 const opening=source.indexOf('{',start);let depth=1,end=opening+1;
 for(;depth&&end<source.length;end++){if(source[end]==='{')depth++;else if(source[end]==='}')depth--;}
 const context=name==='combatEffectiveValue'?{}:{combatEffectiveValue:helper('combatEffectiveValue')};vm.runInNewContext(source.slice(start,end),context);return context[name];
}
test('automatic proposals are shown and explicit manual unknown takes precedence',()=>{
 const value=helper('combatEffectiveValue');
 const job={result:{victim_name:'Supported',first_shot_seconds:1.25},review:{corrections:{first_shot_seconds:null}}};
 assert.equal(value(job,'victim_name'),'Supported');assert.equal(value(job,'first_shot_seconds'),null);
});
test('accepting unchanged proposals does not turn empty fields into manual overrides',()=>{
 const changes=helper('combatChangedCorrections');
 const job={result:{victim_name:'Supported',first_shot_seconds:1.25},review:{corrections:{}}};
 const fields={victim_name:'Supported',first_shot_seconds:'1.25',first_visible_seconds:''};
 assert.deepEqual(JSON.parse(JSON.stringify(changes(job,fields))),{});
 fields.first_shot_seconds='';fields.victim_name='Manual';
 assert.deepEqual(JSON.parse(JSON.stringify(changes(job,fields))),{victim_name:'Manual',first_shot_seconds:null});
});
test('HUD preset is a reviewable geometry suggestion and never confirms player calibration',()=>{
 const preset=helper('combatHudPreset')();
 assert.deepEqual(JSON.parse(JSON.stringify(preset.ammo_region)),[.89,.96,.09,.035]);
 assert.deepEqual(JSON.parse(JSON.stringify(preset.hit_marker_color_bgr)),[85,80,195]);
 assert.equal(preset.killfeed_calibrated,false);assert.equal(preset.player_aliases,undefined);
});
