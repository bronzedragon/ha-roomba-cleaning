"""Administrator-only, read-only schedule execution preview."""
import voluptuous as vol

from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .automation_import import IMPORT_DATA
from .const import DOMAIN
from .discovery import discover
from .execution_preview import build_preview, parse_at, resolve_battery
from .migration import MAPPING_DATA
from .schedule_management import CONTROL_DATA
from .schedule_sync import async_sync_schedules

PREVIEW_SERVICE = "preview_cleaning"


def _observe(hass, robot):
    registry = er.async_get(hass)
    vacuum = registry.async_get(robot["entity_id"])
    state = hass.states.get(robot["entity_id"])
    readings = {}
    if state and state.state not in ("unknown", "unavailable"):
        readings[robot["entity_id"] + ":battery_level"] = state.attributes.get("battery_level")
    if vacuum and vacuum.device_id:
        for item in er.async_entries_for_device(registry, vacuum.device_id):
            if (item.platform != "roomba_plus" or item.config_entry_id != vacuum.config_entry_id
                    or item.disabled_by is not None or not item.entity_id.startswith("sensor.")):
                continue
            sensor = hass.states.get(item.entity_id)
            if (sensor and sensor.attributes.get("device_class") == "battery"
                    and sensor.attributes.get("unit_of_measurement") == "%"):
                readings[item.entity_id] = sensor.state
    return {"vacuum_state": state.state if state else "unknown",
            "battery": resolve_battery(readings)}


async def async_fresh_preview(hass, entry, instant):
    """Shared, read-only preflight for previews and manual commissioning."""
    inventory = await discover(hass, dict(entry.data.get(MAPPING_DATA, {})))
    await async_sync_schedules(hass, inventory, dict(entry.data.get(CONTROL_DATA, {})),
                               entry.data.get(IMPORT_DATA))
    observations = {r["key"]: _observe(hass, r) for r in inventory["robots"]
                    if r["provider"] == "roomba_plus"}
    services = {action: hass.services.has_service("roomba_plus", action)
                for action in ("clean_room", "clean_zone")}
    return inventory, build_preview(inventory, instant, dt_util.now(), observations, services)

def register_preview_service(hass, entry):
    async def handle(call):
        user_id = call.context.user_id
        user = await hass.auth.async_get_user(user_id) if user_id else None
        if user is None or not user.is_admin:
            raise HomeAssistantError("An authenticated administrator is required")
        try:
            instant = parse_at(call.data["at"], dt_util.now().tzinfo)
        except (TypeError, ValueError) as err:
            raise HomeAssistantError("Use an ISO timestamp with offset, e.g. 2026-12-19T19:00:00-05:00") from err
        _, preview = await async_fresh_preview(hass, entry, instant)
        preview["automatic_execution_armed"] = entry.runtime_data.scheduler._armed()
        return preview

    hass.services.async_register(DOMAIN, PREVIEW_SERVICE, handle,
                                 schema=vol.Schema({vol.Required("at"): str}),
                                 supports_response=SupportsResponse.ONLY)
