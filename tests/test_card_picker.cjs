const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const source = fs.readFileSync(path.join(__dirname,"../custom_components/roomba_cleaning/www/schedule-card.js"),"utf8");
let card;
let definitions = 0;
const window = {customCards: [{type:"other-card",name:"Other"}]};
const customElements = {
  get(type) {return type === "roomba-cleaning-schedule-card" ? card : undefined;},
  define(type, klass) {assert.equal(type,"roomba-cleaning-schedule-card"); card=klass; definitions++;}
};
for (let i=0;i<2;i++) {
  vm.runInNewContext(source,{window,customElements,HTMLElement:class {}});
}
assert.equal(definitions,1);
assert.equal(window.customCards.length,2);
const registered = window.customCards.find(c=>c.type==="roomba-cleaning-schedule-card");
assert.equal(registered.name,"Roomba Cleaning Manager");
assert.equal(card.getStubConfig().entity,"sensor.roomba_cleaning_manager_inventory");
console.log("Picker metadata, default configuration and duplicate guard passed");
