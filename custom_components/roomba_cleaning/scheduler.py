"""Native schedule dispatcher; explicit opt-in, bounded starts, no retry."""
import asyncio
import logging
from datetime import timedelta

import voluptuous as vol
from homeassistant.core import callback, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .automation_import import IMPORT_DATA
from .commission_service import observe_legacy
from .commissioning import LEGACY_REMOVAL_DATA, check_cooldown, verify_observation
from .const import DOMAIN
from .execution_preview import build_preview
from .preview_service import _observe, async_fresh_preview
from .schedule_management import CONTROL_DATA, control_value, schedule_candidates
from .scheduler_model import (
    ARM_CONFIRMATION, EXECUTION_DATA, append_slot, due_starts, history_valid,
    room_group, slot_key, within_deadline,
)

_LOGGER = logging.getLogger(__name__)
ARM_SERVICE = "set_automatic_execution"


class CleaningScheduler:
    """Own timer, deduplication and dispatch lifetime for one config entry."""

    def __init__(self, hass, entry, coordinator):
        self.hass = hass
        self.entry = entry
        self.coordinator = coordinator
        self.store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.scheduled_history")
        self.history = {}
        self.storage_ok = False
        self.after = dt_util.now()
        self.wake = False
        self.stopped = False
        self.runtime_ready = False
        self.unsubscribers = []
        self.last_error = None

    def reset_window(self):
        self.after = dt_util.now()
        self.wake = False

    def _armed(self):
        policy = self.entry.data.get(EXECUTION_DATA, {})
        plan = self.entry.data.get(IMPORT_DATA) or {}
        return (policy.get("enabled") is True and bool(plan.get("id"))
                and policy.get("plan_id") == plan.get("id"))

    def _legacy(self):
        return observe_legacy(self.hass, self.entry.data.get(IMPORT_DATA),
                              self.entry.data.get(LEGACY_REMOVAL_DATA))

    def diagnostics(self, legacy=None, inventory=None):
        legacy = legacy if legacy is not None else self._legacy()
        inventory = inventory if inventory is not None else (self.coordinator.data or {})
        sync_ready = inventory.get("schedule_sync_status") == "complete" and all(
            room.get("schedule_sync_status") in ("configured", "empty")
            for robot in inventory.get("robots", []) if robot["provider"] == "roomba_plus"
            for room in robot["rooms"])
        master = control_value(self.entry.data.get(CONTROL_DATA, {}), "global")
        armed = self._armed()
        enabled = (armed and master and self.storage_ok and self.hass.is_running
                   and legacy["ready"] and sync_ready and not self.stopped)
        recent = sorted(self.history.values(), key=lambda r: r["slot"], reverse=True)[:20]
        return {"automatic_execution_armed": armed, "cleaning_execution_enabled": enabled,
                "scheduler_storage_ok": self.storage_ok, "scheduler_last_error": self.last_error,
                "scheduler_history_count": len(self.history), "scheduler_recent_history": recent}

    async def async_initialize(self):
        try:
            data = await self.store.async_load()
            data = {} if data is None else data
            if not history_valid(data):
                raise ValueError("Invalid scheduled execution history")
            self.history = data
            self.storage_ok = True
        except Exception:
            self.last_error = "history_storage_unavailable"
            _LOGGER.exception("Scheduled cleaning history unavailable; automatic dispatch blocked")

    def start(self):
        self.reset_window()
        self.unsubscribers.append(async_track_time_interval(
            self.hass, self.async_tick, timedelta(seconds=5)))
        self.unsubscribers.append(self.hass.bus.async_listen("state_changed", self._native_state_changed))

    @callback
    def _native_state_changed(self, event):
        entity = event.data.get("entity_id", "")
        new = event.data.get("new_state")
        if not entity.startswith("schedule.") or not new or new.state != "on" or not self._armed():
            return
        current = self.coordinator.data or {"robots": []}
        if entity in schedule_candidates(current).values():
            self.wake = True

    async def stop(self):
        self.stopped = True
        for unsubscribe in self.unsubscribers:
            unsubscribe()
        self.unsubscribers.clear()
        # No second submission after unload begins; let an existing call finish.
        async with self.coordinator.dispatch_lock:
            pass

    async def _save_history(self, history):
        try:
            await self.store.async_save(history)
            self.history = history
        except Exception:
            self.storage_ok = False
            self.last_error = "history_storage_write_failed"
            raise

    async def async_set_armed(self, enabled):
        if not enabled:
            # Disarm immediately, even while a provider call is in progress.
            self.hass.config_entries.async_update_entry(
                self.entry, data={**self.entry.data, EXECUTION_DATA: {"enabled": False}})
            self.reset_window()
            await self.coordinator.async_request_refresh()
            return self.diagnostics()
        if self.coordinator.dispatch_lock.locked():
            raise HomeAssistantError("Another cleaning dispatch is in progress")
        async with self.coordinator.dispatch_lock:
            if self.stopped or not self.storage_ok or not self.hass.is_running:
                raise HomeAssistantError("Scheduler or history storage is not ready")
            if not control_value(self.entry.data.get(CONTROL_DATA, {}), "global"):
                raise HomeAssistantError("Enable the master scheduling permission first")
            if not self._legacy()["ready"]:
                raise HomeAssistantError("Legacy automation gate is not ready")
            original = self.entry.data
            inventory, _ = await async_fresh_preview(self.hass, self.entry, dt_util.now())
            if original != self.entry.data or not self._legacy()["ready"]:
                raise HomeAssistantError("Configuration changed during arming")
            if inventory.get("schedule_sync_status") != "complete" or any(
                room.get("schedule_sync_status") not in ("configured", "empty")
                for robot in inventory["robots"] if robot["provider"] == "roomba_plus"
                for room in robot["rooms"]
            ):
                raise HomeAssistantError("All room/zone schedule helpers must be synchronized")
            if not inventory.get("schedule_configured_count"):
                raise HomeAssistantError("No configured native cleaning schedules")
            plan = self.entry.data.get(IMPORT_DATA) or {}
            now = dt_util.now()
            self.hass.config_entries.async_update_entry(
                self.entry, data={**self.entry.data, EXECUTION_DATA: {
                    "enabled": True, "plan_id": plan["id"], "armed_at": now.isoformat()}})
            self.reset_window()
            await self.coordinator.async_request_refresh()
            return self.diagnostics()

    async def async_tick(self, _now):
        if self.stopped or not self.storage_ok:
            return
        if not self.hass.is_running:
            self.runtime_ready = False
            self.reset_window()
            return
        if not self.runtime_ready:
            self.runtime_ready = True
            self.reset_window()
            return
        if not self._armed():
            self.reset_window()
            return
        if self.coordinator.dispatch_lock.locked():
            return
        now = dt_util.now()
        cached = self.coordinator.data or {"robots": []}
        starts = due_starts(cached, self.after, now, self.history)
        if not starts and not self.wake:
            return
        self.wake = False
        async with self.coordinator.dispatch_lock:
            if self.stopped or not self._armed():
                return
            try:
                original = self.entry.data
                inventory, _ = await async_fresh_preview(self.hass, self.entry, now)
                if original != self.entry.data:
                    return
                current = dt_util.now()
                starts = due_starts(inventory, self.after, current, self.history)
                for instant in starts:
                    if self.stopped or not self._armed() or original != self.entry.data:
                        break
                    await self._process_slot(inventory, instant, original)
                self.last_error = None
            except Exception:
                self.last_error = self.last_error or "scheduler_preflight_or_dispatch_error"
                _LOGGER.exception("Scheduled cleaning evaluation failed; no automatic retries of reserved slots")
            finally:
                await self.coordinator.async_request_refresh()

    def _helpers_on(self, inventory, group):
        candidates = schedule_candidates(inventory)
        for target in group["targets"]:
            entity = candidates.get(target["key"])
            state = self.hass.states.get(entity) if entity else None
            if not state or state.state != "on":
                return False
        return True

    def _preflight(self, inventory, group, robot, instant, original):
        if self.stopped or not self._armed() or original != self.entry.data:
            raise ValueError("configuration_changed_or_disarmed")
        if not self.hass.is_running or not within_deadline(instant, dt_util.now()):
            raise ValueError("submission_window_expired")
        if not self._legacy()["ready"]:
            raise ValueError("legacy_automation_gate_blocked")
        if not self._helpers_on(inventory, group):
            raise ValueError("native_schedule_not_active")
        if not self.hass.services.has_service("roomba_plus", "clean_room"):
            raise ValueError("provider_action_unavailable")
        verify_observation(group, _observe(self.hass, robot))

    async def _process_slot(self, inventory, instant, original):
        robots = {r["entity_id"]: r for r in inventory["robots"] if r["provider"] == "roomba_plus"}
        observations = {r["key"]: _observe(self.hass, r) for r in robots.values()}
        services = {a: self.hass.services.has_service("roomba_plus", a)
                    for a in ("clean_room", "clean_zone")}
        preview = build_preview(inventory, instant, dt_util.now(), observations, services)
        record = {"slot": slot_key(instant), "start": instant.isoformat(),
                  "processed_at": dt_util.now().isoformat(), "status": "reserved",
                  "groups": [], "skipped_targets": preview["skipped_targets"]}
        pending = []
        attempts = await self.coordinator.dispatch_attempts.async_load()
        attempts = {} if attempts is None else attempts
        if not isinstance(attempts, dict):
            raise ValueError("Invalid shared dispatch attempt history")
        for group in preview["groups"]:
            result = {"robot": group["robot"], "entity_id": group["entity_id"],
                      "targets": [{"name": t["name"], "passes": t["passes"]} for t in group["targets"]],
                      "battery": group["battery"], "status": "skipped", "reasons": list(group["blockers"])}
            record["groups"].append(result)
            if result["reasons"]:
                continue
            robot = robots[group["entity_id"]]
            try:
                room_group(preview, group)
                self._preflight(inventory, group, robot, instant, original)
                check_cooldown(attempts, robot["key"], dt_util.now())
            except ValueError as err:
                result["reasons"].append(str(err))
                continue
            action = group["proposed_action"]
            result["status"] = "attempt_recorded"
            result["action"] = action
            attempt = {"attempted_at": dt_util.now().isoformat(), "robot_entity_id": group["entity_id"],
                       "reference_start": instant.isoformat(), "action": action, "status": "attempt_recorded"}
            attempts[robot["key"]] = attempt
            pending.append((group, robot, result, attempt))

        # A slot is consumed even if all targets were skipped. Persist BEFORE any
        # provider call; crashes cannot replay either robot's reservation.
        history = append_slot(self.history, record)
        await self._save_history(history)
        if pending:
            await self.coordinator.dispatch_attempts.async_save(attempts)

        async def submit(group, robot, result, attempt):
            try:
                self._preflight(inventory, group, robot, instant, original)
            except ValueError as err:
                result["status"] = attempt["status"] = "aborted_before_submission"
                result["reasons"].append(str(err))
                return
            try:
                async with asyncio.timeout(60):
                    await self.hass.services.async_call(
                        "roomba_plus", "clean_room",
                        {"entity_id": group["entity_id"], **group["proposed_action"]["data"]},
                        blocking=True)
                result["status"] = attempt["status"] = "provider_call_completed"
                result["mission_verified"] = False
            except Exception:
                result["status"] = attempt["status"] = "submission_failed_or_unknown"
                result["reasons"].append("provider_call_failed_or_timed_out_no_retry")
                _LOGGER.warning("Scheduled cleaning submission failed or unknown for %s", group["entity_id"])

        # Same-time robots are independent. Both reservations are persisted first.
        if pending:
            await asyncio.gather(*(submit(*item) for item in pending))
            await self.coordinator.dispatch_attempts.async_save(attempts)
        record["status"] = "processed"
        await self._save_history(history)


def register_scheduler_service(hass, entry, scheduler):
    async def handle(call):
        user_id = call.context.user_id
        user = await hass.auth.async_get_user(user_id) if user_id else None
        if user is None or not user.is_admin:
            raise HomeAssistantError("An authenticated administrator is required")
        enabled = call.data["enabled"]
        if enabled and call.data.get("confirmation") != ARM_CONFIRMATION:
            raise HomeAssistantError("Explicit ENABLE AUTOMATIC CLEANING confirmation is required")
        return await scheduler.async_set_armed(enabled)

    hass.services.async_register(
        DOMAIN, ARM_SERVICE, handle,
        schema=vol.Schema({vol.Required("enabled"): bool, vol.Optional("confirmation"): str}),
        supports_response=SupportsResponse.ONLY)
