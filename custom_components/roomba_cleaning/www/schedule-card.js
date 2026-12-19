/* Roomba Cleaning Manager 0.3.1: native schedule provisioning.
 * Uses the current authenticated Home Assistant frontend session.
 * Imports into verified empty helpers only; never deletes schedules.
 */
class RoombaCleaningScheduleCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode: "open"});
    this._busy = false;
    this._message = "Refresh to inspect the native schedule collection.";
    this._items = null;
  }
  setConfig(config) {
    this._entity = config.entity || "sensor.roomba_cleaning_manager_inventory";
    this.render();
  }
  set hass(hass) {
    this._hass = hass;
    const current = hass.states[this._entity];
    if (current !== this._inventory) {
      this._inventory = current;
      if (!this._busy) this.render();
    }
  }
  static getStubConfig() {
    return {entity: "sensor.roomba_cleaning_manager_inventory"};
  }
  getCardSize() { return 5; }
  rooms() {
    return (this._inventory?.attributes?.robots || []).flatMap(
      robot => robot.rooms.map(room => ({...room, robot: robot.name}))
    );
  }
  matches(item, room) {
    return [room.schedule_marker, room.native_schedule_marker].some(marker =>
      /^rcm_[a-f0-9]{20}$/.test(marker || "") &&
      new RegExp("(?:^|_)" + marker + "(?:_[0-9]+)?$").test(item.id || "")
    );
  }
  status(room) {
    if (room.identity_status === "provisional") return "Zone identity pending";
    if (room.schedule_status === "migration_pending") return "Migration pending";
    if (room.schedule_status === "conflict") return "Conflict";
    if (!this._items) return "Not checked";
    const hits = this._items.filter(item => this.matches(item, room));
    const registered = room.schedule_candidates || [];
    if (hits.length > 1 || registered.length > 1) return "Conflict";
    if (registered.length && (!hits.length || registered[0].storage_id !== hits[0].id)) return "Registry conflict";
    if (hits.length === 1) return registered[0]?.disabled ? "Disabled helper" : "Exists";
    return room.available ? "Missing" : "Unavailable";
  }
  eligible(room) {
    return room.provision_allowed === true && room.available &&
      /^rcm_[a-f0-9]{20}$/.test(room.creation_marker || "") &&
      this.status(room) === "Missing";
  }
  canCreate() {
    return !this._busy && this._hass?.user?.is_admin && this._items &&
      this._inventory?.attributes?.schedule_provisioning_paused === false &&
      this.rooms().some(r => this.eligible(r)) &&
      !this.rooms().some(r => ["Conflict", "Registry conflict"].includes(this.status(r)));
  }
  async refresh() {
    if (this._busy) return;
    this._busy = true;
    this.render();
    try {
      const items = await this._hass.callWS({type:"schedule/list"});
      if (!Array.isArray(items)) throw new Error("Unexpected schedule/list response");
      this._items = items;
      this._message = "Native schedule collection checked.";
    } catch (error) {
      this._items = null;
      this._message = "Cannot read schedules: " + (error.message || String(error));
    } finally {
      this._busy = false;
      this.render();
    }
  }
  async provision() {
    if (!this.canCreate()) return;
    const count = this.rooms().filter(r => this.eligible(r)).length;
    if (!window.confirm("Create up to " + count + " empty schedules? Review any manually named existing helpers first. No existing schedules or automations will be changed.")) return;
    this._busy = true;
    this.render();
    let created = 0;
    try {
      const keys = this.rooms().filter(r => this.eligible(r)).map(r => r.key);
      for (const key of keys) {
        const items = await this._hass.callWS({type:"schedule/list"});
        if (!Array.isArray(items)) throw new Error("Unexpected schedule/list response");
        this._items = items;
        if (this._inventory?.attributes?.schedule_provisioning_paused !== false) throw new Error("Provisioning gate closed");
        const rooms = this.rooms();
        if (rooms.some(r => ["Conflict", "Registry conflict"].includes(this.status(r)))) throw new Error("Schedule conflict");
        const matches = rooms.filter(r => r.key === key);
        if (matches.length !== 1) throw new Error("Target disappeared or became ambiguous");
        const room = matches[0];
        if (!this.eligible(room)) continue;
        const owners = rooms.filter(r => [r.schedule_marker, r.native_schedule_marker].includes(room.creation_marker));
        if (owners.length !== 1) throw new Error("Marker collision");
        const payload = {
          type:"schedule/create",
          name: room.robot + " " + room.name.trim() + " Schedule " + room.creation_marker,
          icon:"mdi:calendar-clock",
          monday:[], tuesday:[], wednesday:[], thursday:[],
          friday:[], saturday:[], sunday:[]
        };
        const item = await this._hass.callWS(payload);
        created++;
        if (!item || !this.matches(item, room)) {
          throw new Error("Created helper returned an unexpected storage ID; stopped to prevent duplicates.");
        }
        this._items = [...items, item];
        this._message = "Created " + created + " empty schedule(s).";
        this.render();
      }
      this._message = "Finished: " + created + " new empty schedule(s). Existing helpers unchanged.";
    } catch (error) {
      this._message = "Stopped after " + created + " creation(s): " + (error.message || String(error)) + ". Refresh before retrying.";
      this._items = null;
    } finally {
      this._busy = false;
      this.render();
    }
  }
  get importDays() { return ["monday","tuesday","wednesday","thursday","friday","saturday","sunday"]; }
  get importPlan() { return this._inventory?.attributes?.automation_import_plan; }
  stable(value) {
    if (Array.isArray(value)) return value.map(v => this.stable(v));
    if (value && typeof value === "object") return Object.fromEntries(
      Object.keys(value).sort().map(k => [k, this.stable(value[k])])
    );
    return value;
  }
  dayShape(item) {
    if (!this.importDays.every(d => Array.isArray(item[d]))) return null;
    return Object.fromEntries(this.importDays.map(d => [d, item[d].map(block => ({
      ...block,
      from: typeof block.from === "string" && /^\d\d:\d\d$/.test(block.from) ? block.from + ":00" : block.from,
      to: typeof block.to === "string" && /^\d\d:\d\d$/.test(block.to) ? block.to + ":00" : block.to
    })).sort((a,b) => String(a.from).localeCompare(String(b.from)))]));
  }
  planStatus(row) {
    const rooms = this.rooms().filter(r => r.key === row.target_key);
    if (rooms.length !== 1) return {status:"Target missing or ambiguous"};
    const room = rooms[0];
    const registered = room.schedule_candidates || [];
    if (!room.available || room.identity_status !== "native" ||
        room.schedule_status !== "migration_linked" || registered.length !== 1 ||
        registered[0].disabled || registered[0].storage_id !== row.storage_id) {
      return {status:"Registry association changed"};
    }
    const matches = (this._items || []).filter(item => this.matches(item, room));
    if (matches.length !== 1 || matches[0].id !== row.storage_id) return {status:"Native helper conflict"};
    const item = matches[0];
    const shape = this.dayShape(item);
    const desired = this.dayShape(row.days);
    if (!shape || !desired || typeof item.name !== "string" ||
        Object.keys(item).some(k => !["id","name","icon",...this.importDays].includes(k))) return {status:"Unexpected helper format"};
    if (JSON.stringify(this.stable(shape)) === JSON.stringify(this.stable(desired))) return {status:"Already imported", item};
    if (this.importDays.some(d => shape[d].length)) return {status:"Nonempty — preserved"};
    return {status:"Ready", item};
  }
  canImport() {
    const plan = this.importPlan;
    return !this._busy && this._hass?.user?.is_admin && this._items &&
      this._inventory?.attributes?.schedule_provisioning_paused === false &&
      this._inventory?.attributes?.cleaning_execution_enabled === false &&
      Array.isArray(plan?.rows) && plan.rows.length > 0 &&
      plan.rows.every(row => ["Ready","Already imported"].includes(this.planStatus(row).status)) &&
      plan.rows.some(row => this.planStatus(row).status === "Ready");
  }
  async applyImport() {
    if (!this.canImport()) return;
    const plan = this.importPlan;
    if (!window.confirm("Import " + plan.automation_count + " legacy routines into " + plan.helper_count +
      " empty schedule helpers? Existing automations stay unchanged. Cleaning execution remains disabled.")) return;
    this._busy = true;
    let changed = 0;
    this.render();
    try {
      for (const row of plan.rows) {
        const items = await this._hass.callWS({type:"schedule/list"});
        if (!Array.isArray(items)) throw new Error("Unexpected schedule/list response");
        this._items = items;
        if (this.importPlan?.id !== plan.id || this._inventory?.attributes?.schedule_provisioning_paused !== false ||
            this._inventory?.attributes?.cleaning_execution_enabled !== false) throw new Error("Import gate closed");
        if (!plan.rows.every(r => ["Ready","Already imported"].includes(this.planStatus(r).status))) throw new Error("A helper changed or contains existing data");
        const status = this.planStatus(row);
        if (status.status === "Already imported") continue;
        const payload = {type:"schedule/update", schedule_id:status.item.id,
          name:status.item.name, ...row.days};
        if (status.item.icon !== undefined) payload.icon = status.item.icon;
        const updated = await this._hass.callWS(payload);
        changed++;
        if (!updated || updated.id !== row.storage_id) throw new Error("Unexpected update response");
        this._items = [...items.filter(i => i.id !== updated.id), updated];
        if (this.planStatus(row).status !== "Already imported") throw new Error("Update verification failed");
        this._message = "Imported " + changed + " helper(s).";
        this.render();
      }
      this._message = "Import finished: " + changed + " helper(s) updated; existing automations unchanged.";
    } catch (error) {
      this._message = "Import stopped after " + changed + " update(s): " + (error.message || String(error)) + ". Refresh and review before retrying.";
      this._items = null;
    } finally {
      this._busy = false;
      this.render();
    }
  }
  render() {
    const root = this.shadowRoot;
    root.innerHTML = `<style>
      ha-card{padding:16px} h2{font-size:20px;margin:0 0 10px}
      p{margin:8px 0;color:var(--secondary-text-color)}
      .actions{display:flex;gap:8px;flex-wrap:wrap}
      button{padding:9px 12px;border:1px solid var(--divider-color);border-radius:6px;background:var(--card-background-color);color:var(--primary-text-color);cursor:pointer}
      button:disabled{opacity:.5;cursor:default}
      .room{display:flex;justify-content:space-between;gap:12px;padding:8px 0;border-bottom:1px solid var(--divider-color)}
      .status{color:var(--secondary-text-color);white-space:nowrap}
    </style><ha-card><h2>Roomba Schedule Provisioning</h2><p id="summary"></p><div class="actions"><button id="refresh">Refresh</button><button id="create">Create missing schedules</button><button id="helpers">Manage helpers</button><button id="import">Import staged routines</button></div><p id="message" role="status"></p><div id="import-plan"></div><div id="rooms"></div></ha-card>`;
    const rooms = this.rooms();
    root.getElementById("summary").textContent = rooms.length + " discovered targets; " + rooms.filter(r => this.status(r) === "Exists").length + " verified native schedules.";
    root.getElementById("message").textContent = this._inventory?.attributes?.schedule_provisioning_paused ? "Schedule creation paused: " + (this._inventory.attributes.schedule_provisioning_reason || "migration pending") + ". " + this._message : this._message;
    root.getElementById("refresh").disabled = this._busy || !this._hass;
    root.getElementById("create").disabled = !this.canCreate();
    root.getElementById("refresh").onclick = () => this.refresh();
    root.getElementById("create").onclick = () => this.provision();
    root.getElementById("helpers").onclick = () => { window.location.assign("/config/helpers"); };
    root.getElementById("import").disabled = !this.canImport();
    root.getElementById("import").onclick = () => this.applyImport();
    const planList = root.getElementById("import-plan");
    const plan = this.importPlan;
    if (plan?.rows?.length) {
      const heading = document.createElement("h3");
      heading.textContent = "Staged import: " + plan.automation_count + " routines, " + plan.block_count + " time blocks";
      planList.append(heading);
      for (const row of plan.rows) {
        const line = document.createElement("p");
        const times = this.importDays.flatMap(d => row.days[d].map(b =>
          d.slice(0,3) + " " + b.from.slice(0,5) + " (" + b.data.rcm_passes + " pass, battery > " + b.data.rcm_battery_above + "%)"));
        line.textContent = row.robot + " · " + row.target + ": " + times.join(", ") +
          " — " + (this._items ? this.planStatus(row).status : "Refresh to inspect");
        planList.append(line);
      }
    }
    const list = root.getElementById("rooms");
    for (const room of rooms) {
      const line = document.createElement("div");
      line.className = "room";
      const name = document.createElement("span");
      name.textContent = room.robot + " · " + room.name + (room.target_type === "zone" ? " (zone)" : "");
      const status = document.createElement("span");
      status.className = "status";
      status.textContent = this.status(room);
      line.append(name,status);
      list.append(line);
    }
  }
}
if (!customElements.get("roomba-cleaning-schedule-card")) {
  customElements.define("roomba-cleaning-schedule-card", RoombaCleaningScheduleCard);
}


// Advertise the bundled custom card in the native Add card picker.
window.customCards = window.customCards || [];
if (!window.customCards.some(card => card.type === "roomba-cleaning-schedule-card")) {
  window.customCards.push({
    type: "roomba-cleaning-schedule-card",
    name: "Roomba Cleaning Manager",
    description: "Provision native cleaning schedules and review or apply staged routine imports.",
    preview: false
  });
}
