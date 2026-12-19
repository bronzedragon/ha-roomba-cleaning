"""Explicit one-time live room commissioning; no automatic schedule dispatcher."""
import logging

import voluptuous as vol
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .automation_import import IMPORT_DATA
from .commissioning import (
    CONFIRMATION, LEGACY_REMOVAL_DATA, LEGACY_READY_STATES, REMOVAL_CONFIRMATION,
    build_removal_acknowledgement, check_cooldown, legacy_gate, select_group, verify_observation,
)
from .const import DOMAIN
from .execution_preview import parse_at
from .preview_service import _observe, async_fresh_preview

_LOGGER = logging.getLogger(__name__)
COMMISSION_SERVICE = "commission_cleaning"
ACK_REMOVAL_SERVICE = "acknowledge_legacy_removal"
SCHEMA = vol.Schema({
    vol.Required("reference_start"): str,
    vol.Required("robot_entity_id"): str,
    vol.Required("expected_rooms"): vol.All([str], vol.Length(min=1)),
    vol.Required("expected_passes"): vol.In((1, 2)),
    vol.Required("confirmation"): vol.In((CONFIRMATION,)),
})


def observe_legacy(hass, plan, acknowledgement=None):
    """Read current state, without disabling, starting, or editing automations."""
    registry = er.async_get(hass)
    observations = []
    seen = set()
    for state in hass.states.async_all("automation"):
        seen.add(state.entity_id)
        item = registry.async_get(state.entity_id)
        ids = {str(state.attributes["id"])} if state.attributes.get("id") is not None else set()
        if item and item.platform == "automation":
            ids.add(str(item.unique_id))
        observations.append({"ids": ids, "entity_id": state.entity_id,
                             "state": state.state, "current": state.attributes.get("current", 0)})
    for item in registry.entities.values():
        if (item.platform == "automation" and item.entity_id.startswith("automation.")
                and item.entity_id not in seen):
            observations.append({"ids": {str(item.unique_id)}, "entity_id": item.entity_id,
                                 "state": None, "current": None, "registry_only": True})
    gate = legacy_gate(plan, observations, acknowledgement)
    if not hass.is_running or not hass.services.has_service("automation", "reload"):
        gate["ready"] = False
        gate["status"] = "automation_runtime_not_ready"
    return gate


def register_commission_service(hass, entry):
    lock = entry.runtime_data.dispatch_lock
    store = entry.runtime_data.dispatch_attempts

    def require_legacy():
        status = observe_legacy(hass, entry.data.get(IMPORT_DATA), entry.data.get(LEGACY_REMOVAL_DATA))
        if not status["ready"]:
            issues = [r["alias"] + ": " + r["status"] for r in status["rows"] if r["status"] not in LEGACY_READY_STATES]
            raise HomeAssistantError("Legacy automation check blocked commissioning: " +
                                     (", ".join(issues) or status["status"]))
        return status

    async def acknowledge_removal(call):
        user_id = call.context.user_id
        user = await hass.auth.async_get_user(user_id) if user_id else None
        if user is None or not user.is_admin:
            raise HomeAssistantError("An authenticated administrator is required")
        if lock.locked():
            raise HomeAssistantError("Another commissioning request is in progress")
        async with lock:
            if entry.runtime_data.scheduler._armed():
                raise HomeAssistantError("Disarm automatic execution before changing legacy acknowledgement")
            plan = entry.data.get(IMPORT_DATA)
            gate = observe_legacy(hass, plan)
            try:
                acknowledgement = build_removal_acknowledgement(
                    plan, gate, call.data["plan_id"], dt_util.now())
            except ValueError as err:
                raise HomeAssistantError(str(err)) from err
            hass.config_entries.async_update_entry(
                entry, data={**entry.data, LEGACY_REMOVAL_DATA: acknowledgement})
            await entry.runtime_data.async_request_refresh()
            return {"saved": True, "acknowledgement": acknowledgement,
                    "legacy_automation_gate": observe_legacy(hass, plan, acknowledgement),
                    "commands_sent": 0, "automatic_execution_enabled": False}

    async def handle(call):
        user_id = call.context.user_id
        user = await hass.auth.async_get_user(user_id) if user_id else None
        if user is None or not user.is_admin:
            raise HomeAssistantError("An authenticated administrator is required")
        if lock.locked():
            raise HomeAssistantError("Another commissioning request is in progress")
        async with lock:
            if entry.runtime_data.scheduler._armed():
                raise HomeAssistantError("Disarm automatic execution before manual commissioning")
            require_legacy()
            original = entry.data
            try:
                instant = parse_at(call.data["reference_start"], dt_util.now().tzinfo)
                inventory, preview = await async_fresh_preview(hass, entry, instant)
                group = select_group(preview, call.data["robot_entity_id"],
                                     call.data["expected_rooms"], call.data["expected_passes"])
                robots = [r for r in inventory["robots"]
                          if r["entity_id"] == group["entity_id"] and r["provider"] == "roomba_plus"]
                if len(robots) != 1:
                    raise ValueError("Robot identity changed")
                robot = robots[0]
                records = await store.async_load()
                if records is None:
                    records = {}
                now = dt_util.now()
                check_cooldown(records, robot["key"], now)
                if original != entry.data:
                    raise ValueError("Manager configuration changed during preflight; preview again")
                require_legacy()
                verify_observation(group, _observe(hass, robot))
            except ValueError as err:
                raise HomeAssistantError(str(err)) from err

            action = group["proposed_action"]
            record = {"attempted_at": now.isoformat(), "robot_entity_id": group["entity_id"],
                      "reference_start": instant.isoformat(), "action": action,
                      "status": "attempt_recorded"}
            records[robot["key"]] = record
            # Persist before the provider call. A crash/timeout cannot cause a retry.
            await store.async_save(records)
            try:
                if original != entry.data:
                    raise ValueError("Manager configuration changed before submission")
                require_legacy()
                verify_observation(group, _observe(hass, robot))
                if not hass.services.has_service("roomba_plus", "clean_room"):
                    raise ValueError("Roomba+ clean_room is no longer available")
            except (ValueError, HomeAssistantError) as err:
                record["status"] = "aborted_before_submission"
                await store.async_save(records)
                raise HomeAssistantError(str(err)) from err

            try:
                # No generic dispatch from user data, and no automatic retry.
                await hass.services.async_call(
                    "roomba_plus", "clean_room",
                    {"entity_id": group["entity_id"], **action["data"]},
                    blocking=True, context=call.context,
                )
            except Exception as err:
                record["status"] = "submission_failed_or_unknown"
                await store.async_save(records)
                _LOGGER.warning("Commissioning submission failed or outcome unknown for %s", group["entity_id"])
                raise HomeAssistantError("Provider submission failed or its outcome is unknown. Inspect the robot; do not retry immediately.") from err
            record["status"] = "provider_call_completed"
            await store.async_save(records)
            return {**record, "commands_submitted": 1, "dry_run": False,
                    "automatic_execution_enabled": False,
                    "mission_verified": False,
                    "note": "The provider call returned; verify physical cleaning and room selection. No automatic scheduling is active."}

    hass.services.async_register(DOMAIN, COMMISSION_SERVICE, handle, schema=SCHEMA,
                                 supports_response=SupportsResponse.ONLY)

    hass.services.async_register(
        DOMAIN, ACK_REMOVAL_SERVICE, acknowledge_removal,
        schema=vol.Schema({vol.Required("plan_id"): str,
                           vol.Required("confirmation"): vol.In((REMOVAL_CONFIRMATION,))}),
        supports_response=SupportsResponse.ONLY)
