/* Standalone card behavior checks; no HA instance needed. */
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
let Card;
const context = {
  HTMLElement: class {},
  customElements: {get() {return undefined;}, define(name, klass) {Card = klass;}},
  window: {confirm() {return true;}},
};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../custom_components/roomba_cleaning/www/schedule-card.js"), "utf8"), context);
const old = "rcm_" + "a".repeat(20);
const native = "rcm_" + "b".repeat(20);
const room = {key:"room", name:"Kitchen", robot:"Rosie", available:true,
  schedule_status:"migration_missing", schedule_marker:old,
  native_schedule_marker:native, creation_marker:native,
  provision_allowed:true, schedule_candidates:[]};
const card = Object.create(Card.prototype);
card.render = () => {};
card.rooms = () => [room];
card._inventory = {attributes:{schedule_provisioning_paused:false}};
card._items = [];
card._busy = false;
let writes = 0;
let items = [];
card._hass = {user:{is_admin:true}, async callWS(payload) {
  if (payload.type === "schedule/list") return [...items];
  assert.equal(payload.type, "schedule/create");
  assert.ok(payload.name.endsWith(native));
  assert.ok(payload.monday.length === 0 && payload.sunday.length === 0);
  writes++;
  const item = {id:"rosie_kitchen_schedule_"+native};
  items.push(item);
  return item;
}};
(async () => {
  assert.equal(card.status(room), "Missing");
  assert.equal(card.canCreate(), true);
  await card.provision();
  assert.equal(writes, 1);
  assert.equal(card.status(room), "Exists");
  await card.provision();
  assert.equal(writes, 1);
  card._items = [{id:"old_"+old}];
  assert.equal(card.status(room), "Exists");
  card._items.push({id:"new_"+native});
  assert.equal(card.status(room), "Conflict");
  assert.equal(card.canCreate(), false);
  card._items = [];
  card._inventory.attributes.schedule_provisioning_paused = true;
  assert.equal(card.canCreate(), false);
  console.log("Card checks passed: creation, repeated click, legacy match, conflict and paused gate");
})().catch(err => {console.error(err); process.exitCode = 1;});
