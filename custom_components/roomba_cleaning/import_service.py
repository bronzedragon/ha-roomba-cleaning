"""Administrator-only preview and staging of imported schedule blocks."""
import asyncio

import voluptuous as vol
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError

from .automation_import import IMPORT_DATA, build_plan
from .const import DOMAIN
from .discovery import discover
from .migration import MAPPING_DATA

IMPORT_SERVICE = "import_legacy_automations"
SCHEMA = vol.Schema({
    vol.Required("automations"): [dict],
    vol.Required("legacy_robots"): dict,
    vol.Optional("confirm", default=False): bool,
})


def register_import_service(hass, entry):
    lock = asyncio.Lock()

    async def handle(call):
        user_id = call.context.user_id
        user = await hass.auth.async_get_user(user_id) if user_id else None
        if user is None or not user.is_admin:
            raise HomeAssistantError("An authenticated administrator is required")
        async with lock:
            inventory = await discover(hass, dict(entry.data.get(MAPPING_DATA, {})))
            try:
                plan = build_plan(call.data["automations"], call.data["legacy_robots"], inventory)
            except (ValueError, KeyError, TypeError) as err:
                raise HomeAssistantError(f"Import rejected: {err}") from err
            if call.data["confirm"]:
                existing = entry.data.get(IMPORT_DATA)
                if existing and existing["id"] != plan["id"]:
                    raise HomeAssistantError("A different import plan is staged; no silent replacement")
                hass.config_entries.async_update_entry(entry, data={**entry.data, IMPORT_DATA: plan})
                await entry.runtime_data.async_request_refresh()
            return {"staged": call.data["confirm"], "schedule_changes": 0, **plan}

    hass.services.async_register(DOMAIN, IMPORT_SERVICE, handle,
                                 schema=SCHEMA, supports_response=SupportsResponse.ONLY)
