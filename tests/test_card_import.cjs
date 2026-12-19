const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
let Card;
vm.runInNewContext(fs.readFileSync(path.join(__dirname,"../custom_components/roomba_cleaning/www/schedule-card.js"),"utf8"),{
 HTMLElement:class {}, customElements:{get(){},define(name,klass){Card=klass;}},
 window:{confirm(){return true;}}
});
const card=Object.create(Card.prototype);
card.render=()=>{};
const marker="rcm_"+"a".repeat(20), id="kitchen_"+marker;
const days=Object.fromEntries(card.importDays.map(d=>[d,[]]));
const imported={...days,monday:[{from:"09:00:00",to:"09:01:00",data:{rcm_passes:2,rcm_battery_above:90,rcm_source_id:"1"}}]};
const room={key:"key",schedule_marker:marker,available:true,identity_status:"native",
 schedule_status:"migration_linked",schedule_candidates:[{storage_id:id,disabled:false}]};
const row={target_key:"key",storage_id:id,days:imported};
card.rooms=()=>[room];
card._inventory={attributes:{schedule_provisioning_paused:false,cleaning_execution_enabled:false,
 automation_import_plan:{id:"plan",automation_count:1,helper_count:1,rows:[row]}}};
let items=[{id,name:"Kitchen",icon:"mdi:calendar-clock",...days}];
let writes=0;
card._items=items;
card._hass={user:{is_admin:true},async callWS(payload){
 if(payload.type==="schedule/list")return items;
 assert.equal(payload.type,"schedule/update");
 assert.equal(payload.schedule_id,id);
 assert.equal(payload.name,"Kitchen");
 writes++;
 items=[{id,name:payload.name,icon:payload.icon,...imported}];
 return items[0];
}};
(async()=>{
 assert.equal(card.planStatus(row).status,"Ready");
 assert.equal(card.canImport(),true);
 await card.applyImport();
 assert.equal(writes,1);
 assert.equal(card.planStatus(row).status,"Already imported");
 await card.applyImport();
 assert.equal(writes,1);
 card._items=[{id,name:"Kitchen",...days,tuesday:[{from:"10:00:00",to:"11:00:00"}]}];
 assert.equal(card.planStatus(row).status,"Nonempty — preserved");
 assert.equal(card.canImport(),false);
 console.log("Import card tests passed: empty-only update, repeat-safe, manual data preserved");
})().catch(e=>{console.error(e);process.exitCode=1});
