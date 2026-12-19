/* Roomba Cleaning Manager 0.6.2: native schedule management.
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
    this._maintenanceOpen = false;
    this._expanded = new Set();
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
      if (this._hass?.callService && this._entity) await this._hass.callService("homeassistant", "update_entity", {entity_id: this._entity});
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
  async updateControls(scope, key, changes) {
    if (this._busy || !this._hass?.user?.is_admin) return;
    this._busy = true;
    this.render();
    try {
      await this._hass.callService("roomba_cleaning", "set_schedule_controls",
        {scope, ...(key ? {key} : {}), ...changes});
      this._message = "Schedule control saved.";
    } catch (error) {
      this._message = "Control update failed: " + (error.message || String(error));
    } finally {
      this._busy = false;
      this.render();
    }
  }
  element(tag, value, className) {
    const el = document.createElement(tag);
    if (value !== undefined) el.textContent = value;
    if (className) el.className = className;
    return el;
  }
  toggle(scope, key, enabled, label) {
    const button = this.element("button", enabled ? "Enabled" : "Disabled", "toggle");
    button.setAttribute("aria-label", label + (enabled ? ": enabled" : ": disabled"));
    button.setAttribute("aria-pressed", String(!!enabled));
    button.disabled = this._busy || !this._hass?.user?.is_admin;
    button.onclick = () => this.updateControls(scope, key, {enabled: !enabled});
    return button;
  }
  formatStart(iso) {
    if (!iso) return "—";
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "—";
    // Preserve the Home Assistant wall time supplied in the ISO timestamp,
    // instead of shifting it to a potentially different browser time zone.
    return iso.slice(0,10) + " " + iso.slice(11,16);
  }
  renderManagement(container) {
    const attrs = this._inventory?.attributes;
    if (!attrs || attrs.schedule_master_enabled === undefined) {
      container.append(this.element("p", "Waiting for schedule-management inventory."));
      return;
    }
    const master = this.element("div", undefined, "management-head");
    const masterText = this.element("div");
    masterText.append(this.element("strong", "Scheduled cleaning permission"),
      this.element("p", attrs.automatic_execution_armed ?
        (attrs.cleaning_execution_enabled ? "Automatic scheduling is armed and enabled." : "Armed, but blocked by a readiness or permission gate.") :
        "Automatic scheduling is disarmed. Arm it explicitly in Developer Tools → Actions."));
    master.append(masterText, this.toggle("global", null, attrs.schedule_master_enabled, "Master scheduling"));
    container.append(master, this.element("p",
      (attrs.schedule_configured_count ?? 0) + " configured · " +
      (attrs.schedule_synced_count ?? 0) + " synced · " +
      (attrs.schedule_weekly_block_count ?? 0) + " weekly blocks"));
    const recent = attrs.scheduler_recent_history || [];
    if (recent.length) {
      const last = recent[0];
      container.append(this.element("p", "Last scheduled start: " + this.formatStart(last.start) +
        " · " + last.status + " · " + (last.groups || []).map(g => g.robot + ": " + g.status).join("; ")));
    }
    if (attrs.schedule_sync_status !== "complete") container.append(this.element("p", "Some schedule contents could not be read. Native helpers are unchanged."));
    for (const robot of attrs.robots || []) {
      if (robot.provider !== "roomba_plus") continue;
      const head = this.element("div", undefined, "management-head robot-head");
      head.append(this.element("h3", robot.name), this.toggle("robot", robot.key, robot.schedule_enabled, robot.name));
      container.append(head);
      const grid = this.element("div", undefined, "week-scroll");
      const table = this.element("table", undefined, "week");
      const header = this.element("tr");
      for (const title of ["Target", "M", "T", "W", "T", "F", "S", "S"]) header.append(this.element("th", title));
      table.append(header);
      const rooms = [...robot.rooms].sort((a,b) => (b.schedule_block_count || 0) - (a.schedule_block_count || 0));
      for (const room of rooms) {
        const line = this.element("tr");
        const name = this.element("td");
        const expand = this.element("button", room.name + (room.target_type === "zone" ? " (zone)" : ""), "room-name");
        expand.setAttribute("aria-expanded", String(this._expanded.has(room.key)));
        expand.onclick = () => {
          if (this._expanded.has(room.key)) this._expanded.delete(room.key);
          else this._expanded.add(room.key);
          this.render();
        };
        name.append(expand);
        const hint = room.schedule_sync_status === "configured" ? (room.schedule_enabled ? "Enabled" : "Disabled") :
          room.schedule_sync_status === "empty" ? "No times" : room.schedule_sync_status;
        name.append(this.element("small", hint));
        line.append(name);
        for (const day of this.importDays) {
          const cell = this.element("td");
          const blocks = room.schedule_week?.[day];
          if (blocks?.length) {
            for (const b of blocks) {
              const block = this.element("span", b.from.slice(0,5), "time-block");
              block.title = b.from + "–" + b.to + " · " + b.effective_passes + " pass(es) · battery > " + b.effective_battery_above + "%";
              if (!room.schedule_effective_enabled) block.classList.add("paused");
              cell.append(block);
            }
          } else cell.textContent = blocks ? "·" : "—";
          line.append(cell);
        }
        table.append(line);
        if (this._expanded.has(room.key)) {
          const detail = this.element("tr");
          const cell = this.element("td");
          cell.colSpan = 8;
          const options = this.element("div", undefined, "policy");
          const disabled = this._busy || !this._hass?.user?.is_admin || room.identity_status !== "native";
          const roomToggle = this.toggle("target", room.key, room.schedule_enabled, room.name);
          roomToggle.disabled = disabled;
          options.append(roomToggle);
          const passLabel = this.element("label", "Passes ");
          const pass = this.element("select");
          for (const [value, text] of [["", "Block/default"], ["1","One"], ["2","Two"]]) {
            const option = this.element("option", text);
            option.value = value;
            pass.append(option);
          }
          pass.value = room.schedule_passes_override ?? "";
          pass.disabled = disabled;
          pass.onchange = () => this.updateControls("target", room.key, {passes: pass.value === "" ? null : Number(pass.value)});
          passLabel.append(pass);
          const batteryLabel = this.element("label", "Battery above (%) ");
          const battery = this.element("input");
          battery.type = "number";
          battery.min = "0";
          battery.max = "99";
          battery.step = "1";
          battery.placeholder = "Block/default";
          battery.value = room.schedule_battery_above_override ?? "";
          battery.disabled = disabled;
          const save = this.element("button", "Save battery");
          save.disabled = disabled;
          save.onclick = () => {
            if (battery.value !== "" && (!battery.checkValidity() || !Number.isFinite(Number(battery.value)))) return;
            this.updateControls("target", room.key, {battery_above: battery.value === "" ? null : Number(battery.value)});
          };
          batteryLabel.append(battery);
          options.append(passLabel, batteryLabel, save);
          cell.append(options, this.element("p", "Next configured start: " + this.formatStart(room.schedule_next_start)));
          if (room.schedule_import_baseline === "edited") cell.append(this.element("p", "Native schedule edited since import."));
          detail.append(cell);
          table.append(detail);
        }
      }
      grid.append(table);
      container.append(grid);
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
      .management-head{display:flex;justify-content:space-between;align-items:center;gap:12px;margin:12px 0}
      .management-head h3{margin:0;font-size:16px}
      .toggle[aria-pressed="true"]{color:var(--success-color,var(--primary-color));border-color:var(--success-color,var(--primary-color))}
      .week-scroll{overflow-x:auto;margin-bottom:16px}
      .week{border-collapse:collapse;width:100%;font-size:12px}
      .week th,.week td{padding:6px 4px;border-bottom:1px solid var(--divider-color);text-align:center}
      .week th:first-child,.week td:first-child{text-align:left}
      .room-name{padding:3px 0;font-weight:500;text-align:left;border:none;background:transparent;white-space:normal}
      .week small{display:block;color:var(--secondary-text-color);font-size:10px}
      .time-block{display:block;padding:4px;margin:2px 0;border-radius:4px;background:var(--primary-color);color:var(--text-primary-color,white);white-space:nowrap}
      .time-block.paused{background:var(--secondary-background-color);color:var(--secondary-text-color)}
      .policy{display:flex;gap:8px;align-items:center;flex-wrap:wrap;text-align:left}
      .policy select,.policy input{background:var(--card-background-color);color:var(--primary-text-color);border:1px solid var(--divider-color);border-radius:4px;padding:6px}
      .policy input{width:85px}
      details{margin-top:12px}
      summary{cursor:pointer;color:var(--secondary-text-color);padding:8px 0}
    </style><ha-card><h2>Roomba Cleaning Manager</h2><div id="management"></div><p id="message" role="status"></p><details id="maintenance"><summary>Schedule maintenance and migration</summary><p id="summary"></p><div class="actions"><button id="refresh">Refresh</button><button id="create">Create missing schedules</button><button id="helpers">Manage helpers</button><button id="import">Import staged routines</button></div><div id="import-plan"></div><div id="rooms"></div></details></ha-card>`;
    this.renderManagement(root.getElementById("management"));
    const maintenance = root.getElementById("maintenance");
    maintenance.open = this._maintenanceOpen;
    maintenance.ontoggle = () => { this._maintenanceOpen = maintenance.open; };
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
    description: "Manage weekly cleaning schedules, permissions and per-target cleaning settings.",
    preview: false
  });
}
