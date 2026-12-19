"""Native persistent scheduling permission switches (never start a robot)."""
from homeassistant.components.switch import SwitchEntity
from homeassistant.core import callback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .schedule_management import CONTROL_DATA, control_value


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    known = set()

    @callback
    def add_discovered():
        new = []
        controls = [("global", None, "Roomba Cleaning Master")]
        for robot in (coordinator.data or {}).get("robots", []):
            if robot["provider"] != "roomba_plus":
                continue
            controls.append(("robot", robot["key"], robot["name"] + " Scheduled Cleaning"))
            for room in robot["rooms"]:
                if room.get("identity_status") == "native":
                    controls.append(("target", room["key"], robot["name"] + " " + room["name"] + " Scheduled Cleaning"))
        for scope, key, name in controls:
            if (scope, key) not in known:
                known.add((scope, key))
                new.append(SchedulingSwitch(coordinator, scope, key, name))
        if new:
            async_add_entities(new)

    add_discovered()
    entry.async_on_unload(coordinator.async_add_listener(add_discovered))


class SchedulingSwitch(CoordinatorEntity, SwitchEntity):
    _attr_icon = "mdi:calendar-check"

    def __init__(self, coordinator, scope, key, name):
        super().__init__(coordinator)
        self.scope = scope
        self.key = key
        self._attr_name = name
        self._attr_unique_id = f"{coordinator.entry.entry_id}_schedule_{scope}_{key or 'all'}"

    @property
    def is_on(self):
        return control_value(self.coordinator.entry.data.get(CONTROL_DATA, {}), self.scope, self.key)

    @property
    def available(self):
        if self.scope == "global":
            return True
        robots = [r for r in (self.coordinator.data or {}).get("robots", []) if r["provider"] == "roomba_plus"]
        if self.scope == "robot":
            return sum(r["key"] == self.key for r in robots) == 1
        return sum(room["key"] == self.key and room.get("identity_status") == "native"
                   for r in robots for room in r["rooms"]) == 1

    async def async_turn_on(self, **kwargs):
        await self.coordinator.async_set_controls(self.scope, self.key, enabled=True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        await self.coordinator.async_set_controls(self.scope, self.key, enabled=False)
        self.async_write_ha_state()
