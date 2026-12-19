const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
let Card;
vm.runInNewContext(fs.readFileSync(path.join(__dirname,"../custom_components/roomba_cleaning/www/schedule-card.js"),"utf8"),{
 HTMLElement:class {}, customElements:{get(){},define(name,klass){Card=klass;}},
 window:{}
});
const card=Object.create(Card.prototype);
card.render=()=>{};
const requests=[];
card._hass={user:{is_admin:true},async callService(domain,service,data){requests.push({domain,service,data});}};
(async()=>{
 await card.updateControls("global",null,{enabled:false});
 await card.updateControls("target","key",{passes:1});
 await card.updateControls("target","key",{battery_above:null});
 assert.equal(requests.length,3);
 assert.equal(requests[0].domain,"roomba_cleaning");
 assert.equal(requests[0].service,"set_schedule_controls");
 assert.equal(requests[0].data.scope,"global");
 assert.equal(requests[0].data.enabled,false);
 assert.equal(requests[1].data.key,"key");
 assert.equal(requests[1].data.passes,1);
 assert.equal(requests[2].data.battery_above,null);
 card._hass.user.is_admin=false;
 await card.updateControls("global",null,{enabled:true});
 assert.equal(requests.length,3);
 assert.equal(card.formatStart("2026-12-21T09:00:00-05:00"),"2026-12-21 09:00");
 console.log("Management card checks passed: scoped writes, reset and administrator guard");
})().catch(e=>{console.error(e);process.exitCode=1});
