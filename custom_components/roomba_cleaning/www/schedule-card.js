/* Roomba Cleaning Manager 0.2.4: native schedule provisioning.
 * Uses the current authenticated Home Assistant frontend session.
 * Never updates or deletes existing schedules.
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
  getCardSize() { return 5; }
  rooms() {
    return (this._inventory?.attributes?.robots || []).flatMap(
      robot => robot.rooms.map(room => ({...room, robot: robot.name}))
    );
  }
  matches(item, room) {
    const marker = room.schedule_marker;
    if (!/^rcm_[a-f0-9]{20}$/.test(marker || "")) return false;
    return new RegExp("(?:^|_)" + marker + "(?:_[0-9]+)?$").test(item.id || "");
  }
  status(room) {
    if (room.identity_status === "provisional") return "Zone identity pending";
    if (room.schedule_status === "migration_pending") return "Migration pending";
    if (room.schedule_status === "migration_linked") return "Mapped · helper registered";
    if (room.schedule_status === "migration_missing") return "Mapped · no helper";
    if (room.schedule_status === "conflict") return "Conflict";
    if (!this._items) return "Not checked";
    const hits = this._items.filter(item => this.matches(item, room));
    if (hits.length > 1) return "Conflict";
    if (hits.length === 1) return "Exists";
    if (room.schedule_candidates?.length) return "Registry conflict";
    return room.available ? "Missing" : "Unavailable";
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
    if (this._busy || !this._hass?.user?.is_admin || this._inventory?.attributes?.schedule_provisioning_paused !== false) return;
    if (!window.confirm("Create empty schedules for available rooms without a generated schedule? Existing schedules will not be changed.")) return;
    this._busy = true;
    this.render();
    let created = 0;
    try {
      const rooms = this.rooms();
      const markers = rooms.map(r => r.schedule_marker);
      for (const room of rooms) {
        // Refresh before each create; never trust stale browser collection data.
        const items = await this._hass.callWS({type:"schedule/list"});
        if (!Array.isArray(items)) throw new Error("Unexpected schedule/list response");
        this._items = items;
        if (this._inventory?.attributes?.schedule_provisioning_paused !== false) throw new Error("Provider migration pending");
        if (!room.provision_allowed || !room.available || !/^rcm_[a-f0-9]{20}$/.test(room.schedule_marker || "")
            || markers.filter(m => m === room.schedule_marker).length !== 1
            || this.status(room) !== "Missing") continue;
        const payload = {
          type:"schedule/create",
          name: room.name.trim() + " Schedule " + room.schedule_marker,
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
    </style><ha-card><h2>Roomba Schedule Provisioning</h2><p id="summary"></p><div class="actions"><button id="refresh">Refresh</button><button id="create">Create missing schedules</button><button id="helpers">Manage helpers</button></div><p id="message" role="status"></p><div id="rooms"></div></ha-card>`;
    const rooms = this.rooms();
    root.getElementById("summary").textContent = rooms.length + " discovered targets; " + rooms.filter(r => this.status(r) === "Exists").length + " verified native schedules.";
    root.getElementById("message").textContent = this._inventory?.attributes?.schedule_provisioning_paused ? "Schedule creation paused until provider migration is complete. " + this._message : this._message;
    root.getElementById("refresh").disabled = this._busy || !this._hass;
    root.getElementById("create").disabled = this._busy || !this._hass?.user?.is_admin || !this._items || !rooms.length || this._inventory?.attributes?.schedule_provisioning_paused !== false;
    root.getElementById("refresh").onclick = () => this.refresh();
    root.getElementById("create").onclick = () => this.provision();
    root.getElementById("helpers").onclick = () => { window.location.assign("/config/helpers"); };
    const list = root.getElementById("rooms");
    for (const room of rooms) {
      const line = document.createElement("div");
      line.className = "room";
      const name = document.createElement("span");
      name.textContent = room.name;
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

