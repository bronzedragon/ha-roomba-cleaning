"""Exercise the scheduler's asynchronous dispatch path with simulated HA APIs."""
import asyncio
from copy import deepcopy
from datetime import datetime, timedelta
import importlib
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "roomba_cleaning"
NAME = "rcm_scheduler_runtime_test"
package = types.ModuleType(NAME)
package.__path__ = [str(ROOT)]
sys.modules[NAME] = package

AT = datetime(2026, 12, 19, 19, tzinfo=ZoneInfo("America/New_York"))
NOW = AT + timedelta(seconds=5)


class FakeStore:
    def __init__(self, *args):
        self.value = None
        self.saves = []
        self.on_save = None

    async def async_load(self):
        return deepcopy(self.value)

    async def async_save(self, value):
        self.value = deepcopy(value)
        self.saves.append(deepcopy(value))
        if self.on_save:
            self.on_save()


def fake_module(name, **attrs):
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    return module


# The pure planning, policy and reservation modules are real. Substitute only
# HA interfaces and provider observations so no installed HA or robot is needed.
stubs = {
    "voluptuous": fake_module("voluptuous"),
    "homeassistant": fake_module("homeassistant"),
    "homeassistant.core": fake_module("homeassistant.core", callback=lambda fn: fn,
                                       SupportsResponse=types.SimpleNamespace(ONLY="only")),
    "homeassistant.exceptions": fake_module("homeassistant.exceptions", HomeAssistantError=RuntimeError),
    "homeassistant.helpers": fake_module("homeassistant.helpers"),
    "homeassistant.helpers.event": fake_module("homeassistant.helpers.event", async_track_time_interval=lambda *a: lambda: None),
    "homeassistant.helpers.storage": fake_module("homeassistant.helpers.storage", Store=FakeStore),
    "homeassistant.util": fake_module("homeassistant.util", dt=types.SimpleNamespace(now=lambda: NOW)),
    NAME + ".commission_service": fake_module(NAME + ".commission_service", observe_legacy=lambda *a: {"ready": True}),
    NAME + ".preview_service": fake_module(NAME + ".preview_service",
        _observe=lambda hass, robot: hass.observations[robot["key"]],
        async_fresh_preview=None),
}
with patch.dict(sys.modules, stubs):
    scheduler_module = importlib.import_module(NAME + ".scheduler")


def target(key, name, region):
    return {"key": key, "name": name, "target_type": "room", "map_id": "map",
            "region_id": str(region), "identity_status": "native", "available": True,
            "schedule_enabled": True, "schedule_status": "migration_linked",
            "schedule_candidates": [{"entity_id": "schedule." + key, "disabled": False}],
            "schedule_sync_status": "configured",
            "schedule_week": {"saturday": [{"from": "19:00:00", "to": "19:01:00",
                                           "effective_passes": 2, "effective_battery_above": 90}]}}


def robot(key, targets):
    return {"key": key, "name": key, "entity_id": "vacuum." + key, "provider": "roomba_plus",
            "rooms": targets, "available": True, "schedule_enabled": True, "discovery_status": "ok"}


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.inventory = {"robots": [robot("upstairs", [target("hall", "Hall", 1),
                                                        target("bath", "Bath", 2)]),
                                     robot("downstairs", [target("office", "Office", 3)])],
                          "schedule_master_enabled": True, "schedule_sync_status": "complete",
                          "schedule_configured_count": 3}
        self.entry = types.SimpleNamespace(entry_id="entry", data={
            "automation_import_plan": {"id": "plan"},
            "automatic_execution": {"enabled": True, "plan_id": "plan"},
            "schedule_controls": {"global_enabled": True}})
        self.coordinator = types.SimpleNamespace(data=self.inventory, dispatch_lock=asyncio.Lock(),
                                                 dispatch_attempts=FakeStore())
        self.calls = []
        self.fail_robot = None
        self.hass = types.SimpleNamespace(
            is_running=True,
            observations={r["key"]: {"vacuum_state": "docked",
                                    "battery": {"value": 100, "sources": {}, "status": "ok"}}
                          for r in self.inventory["robots"]},
            states=types.SimpleNamespace(get=lambda eid: types.SimpleNamespace(state="on")),
            services=types.SimpleNamespace(has_service=lambda *a: True, async_call=self.submit),
        )
        self.scheduler = scheduler_module.CleaningScheduler(self.hass, self.entry, self.coordinator)
        await self.scheduler.async_initialize()

    async def submit(self, domain, service, data, blocking):
        # Confirm writes happened before provider I/O, not merely in memory.
        self.assertIn("2026-12-19T19:00:00", self.scheduler.store.value)
        self.assertEqual(len(self.coordinator.dispatch_attempts.value), 2)
        self.calls.append((domain, service, deepcopy(data)))
        if data["entity_id"] == self.fail_robot:
            raise RuntimeError("simulated provider failure")

    async def process(self):
        await self.scheduler._process_slot(self.inventory, AT, self.entry.data)

    async def test_two_robot_consolidation_and_failure_isolation(self):
        self.fail_robot = "vacuum.upstairs"
        await self.process()
        self.assertEqual(len(self.calls), 2)
        actions = {data["entity_id"]: data for _, _, data in self.calls}
        self.assertEqual(actions["vacuum.upstairs"]["room_name"], ["Bath", "Hall"])
        self.assertEqual(actions["vacuum.downstairs"]["room_name"], ["Office"])
        self.assertTrue(all(d["two_pass"] for d in actions.values()))
        groups = self.scheduler.history["2026-12-19T19:00:00"]["groups"]
        self.assertEqual([g["status"] for g in groups],
                         ["submission_failed_or_unknown", "provider_call_completed"])
        with self.assertRaises(ValueError):
            await self.process()
        self.assertEqual(len(self.calls), 2)

    async def test_master_off_consumes_without_dispatch(self):
        self.inventory["schedule_master_enabled"] = False
        await self.process()
        self.assertEqual(self.calls, [])
        self.assertTrue(all("master_disabled" in g["reasons"]
                            for g in self.scheduler.history["2026-12-19T19:00:00"]["groups"]))

    async def test_disarm_after_reservation_prevents_dispatch(self):
        self.scheduler.store.on_save = lambda: setattr(
            self.entry, "data", {**self.entry.data, "automatic_execution": {"enabled": False}})
        await self.process()
        self.assertEqual(self.calls, [])
        self.assertTrue(all(g["status"] == "aborted_before_submission"
                            for g in self.scheduler.history["2026-12-19T19:00:00"]["groups"]))

    async def test_inactive_native_helpers_are_not_dispatched(self):
        self.hass.states.get = lambda eid: types.SimpleNamespace(state="off")
        await self.process()
        self.assertEqual(self.calls, [])
        self.assertTrue(all("native_schedule_not_active" in g["reasons"]
                            for g in self.scheduler.history["2026-12-19T19:00:00"]["groups"]))


if __name__ == "__main__":
    unittest.main()
