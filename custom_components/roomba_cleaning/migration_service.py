"""Administrator-only mapping preview and confirmation."""
import asyncio

import voluptuous as vol
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN
from .discovery import discover
from .migration import MAPPING_DATA, validate_mappings

SERVICE = "map_legacy_targets"
SCHEMA = vol.Schema({
    vol.Required("mappings"): [{
        vol.Required("legacy_key"): str,
        vol.Required("legacy_entity_id"): str,
        vol.Required("target_key"): str,
    }],
    vol.Optional("confirm", default=False): bool,
})


def register_migration_service(hass, entry):
    lock = asyncio.Lock()

    async def handle(call):
        user_id = call.context.user_id
        user = await hass.auth.async_get_user(user_id) if user_id else None
        if user is None or not user.is_admin:
            raise HomeAssistantError("An authenticated administrator is required")
        async with lock:
            stored = dict(entry.data.get(MAPPING_DATA, {}))
            inventory = await discover(hass, stored)
            try:
                proposed = validate_mappings(call.data["mappings"], stored, inventory)
            except ValueError as err:
                raise HomeAssistantError(str(err)) from err
            # Reconcile only in memory for a preview; no configuration mutation.
            preview = await discover(hass, proposed)
            # Recheck current target identities before committing to prevent a
            # stale discovery from confirming a now-unavailable target.
            try:
                validate_mappings(call.data["mappings"], stored, preview)
            except ValueError as err:
                raise HomeAssistantError(str(err)) from err
            requested = {r["target_key"] for r in call.data["mappings"]}
            results = [
                {"robot": robot["name"], "target": room["name"],
                 "target_key": room["key"], "target_type": room["target_type"],
                 "legacy_key": room.get("legacy_key"),
                 "legacy_entity_id": room.get("legacy_entity_id"),
                 "schedule_status": room["schedule_status"],
                 "schedule_candidates": room["schedule_candidates"]}
                for robot in preview["robots"] if robot["provider"] == "roomba_plus"
                for room in robot["rooms"] if room["key"] in requested
            ]
            if call.data["confirm"]:
                hass.config_entries.async_update_entry(
                    entry, data={**entry.data, MAPPING_DATA: proposed}
                )
                await entry.runtime_data.async_request_refresh()
            return {
                "confirmed": call.data["confirm"],
                "mapping_count": len(proposed),
                "schedule_provisioning_paused": (preview if call.data["confirm"] else inventory)["schedule_provisioning_paused"],
                "proposed_provisioning_paused": preview["schedule_provisioning_paused"],
                "mappings": results,
            }

    hass.services.async_register(
        DOMAIN, SERVICE, handle, schema=SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
