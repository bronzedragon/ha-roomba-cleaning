"""Standalone native schedule synchronization and permission tests."""
from copy import deepcopy
from datetime import datetime, time, timezone
from pathlib import Path
import sys
import types
import unittest
from zoneinfo import ZoneInfo

root = Path(__file__).resolve().parents[1] / "custom_components" / "roomba_cleaning"
package = types.ModuleType("rcm_management_test")
package.__path__ = [str(root)]
sys.modules[package.__name__] = package
from rcm_management_test.schedule_management import (
    DAYS, apply_management, control_update, control_value, normalize_week,
    next_start, schedule_candidates,
)


def inventory():
    return {"robots": [{"provider": "roomba_plus", "key": "robot", "name": "Rosie", "available": True,
                        "rooms": [{"key": "target", "name": "Kitchen", "available": True,
                                   "identity_status": "native", "schedule_status": "migration_linked",
                                   "schedule_candidates": [{"entity_id": "schedule.kitchen", "disabled": False}]}]}]}


def empty():
    return {d: [] for d in DAYS}


def active():
    week = empty()
    week["monday"] = [{"from": time(9), "to": time(9, 1),
                       "data": {"rcm_passes": 2, "rcm_battery_above": 90, "other": "ignored"}}]
    return week


NOW = datetime(2026, 12, 20, 20, tzinfo=ZoneInfo("America/New_York"))


class ManagementTests(unittest.TestCase):
    def test_defaults_and_persistence(self):
        inv = inventory()
        self.assertFalse(control_value({}, "global"))
        self.assertTrue(control_value({}, "robot", "robot"))
        old = control_update({}, inv, "global", enabled=True)
        new = control_update(old, inv, "target", "target", enabled=False, passes=1)
        self.assertTrue(control_value(new, "global"))
        self.assertFalse(control_value(new, "target", "target"))
        self.assertTrue(control_value(old, "target", "target"))
        cleared = control_update(new, inv, "target", "target", passes=None)
        self.assertNotIn("passes", cleared["targets"]["target"])

    def test_reject_invalid_changes(self):
        for scope, key, changes in [("target","unknown",{"enabled":True}),
            ("global","robot",{"enabled":True}), ("target","target",{"passes":True}),
            ("target","target",{"battery_above":100}), ("robot","robot",{"passes":1})]:
            with self.assertRaises(ValueError):
                control_update({}, inventory(), scope, key, **changes)

    def test_sync_and_policy(self):
        inv = inventory()
        controls = {"global_enabled": True, "targets": {"target": {"passes": 1}}}
        original = active()
        response = {"schedule.kitchen": original}
        apply_management(inv, controls, response, NOW)
        room = inv["robots"][0]["rooms"][0]
        self.assertEqual(inv["schedule_synced_count"], 1)
        self.assertEqual(inv["schedule_weekly_block_count"], 1)
        self.assertEqual(room["schedule_next_start"], "2026-12-21T09:00:00-05:00")
        self.assertTrue(room["schedule_effective_enabled"])
        self.assertFalse(inv["cleaning_execution_enabled"])
        block = room["schedule_week"]["monday"][0]
        self.assertEqual(block["effective_passes"], 1)
        self.assertEqual(block["data"]["rcm_passes"], 2)
        self.assertNotIn("other", block["data"])
        self.assertEqual(original, active())

    def test_native_edit_recognized(self):
        inv = inventory()
        plan = {"rows": [{"target_key": "target", "days": active()}]}
        response = {"schedule.kitchen": active()}
        apply_management(inv, {}, response, NOW, plan)
        self.assertEqual(inv["robots"][0]["rooms"][0]["schedule_import_baseline"], "unchanged")
        response["schedule.kitchen"]["monday"][0]["from"] = "08:30:00"
        apply_management(inv, {}, response, NOW, plan)
        self.assertEqual(inv["robots"][0]["rooms"][0]["schedule_import_baseline"], "edited")
        self.assertEqual(inv["robots"][0]["rooms"][0]["schedule_next_start"], "2026-12-21T08:30:00-05:00")

    def test_master_robot_target_and_empty(self):
        for controls in ({}, {"global_enabled":True, "robots":{"robot":False}},
                         {"global_enabled":True, "targets":{"target":{"enabled":False}}}):
            inv = inventory()
            apply_management(inv, controls, {"schedule.kitchen": active()}, NOW)
            room = inv["robots"][0]["rooms"][0]
            self.assertFalse(room["schedule_effective_enabled"])
            self.assertIsNone(inv["schedule_next_enabled_start"])
        inv = inventory()
        apply_management(inv, {"global_enabled":True}, {"schedule.kitchen": empty()}, NOW)
        self.assertEqual(inv["schedule_configured_count"], 0)
        self.assertFalse(inv["robots"][0]["rooms"][0]["schedule_effective_enabled"])

    def test_bad_response_and_duplicate(self):
        inv = inventory()
        week = active()
        week["monday"][0]["data"]["rcm_passes"] = "bad"
        apply_management(inv, {"global_enabled":True}, {"schedule.kitchen":week}, NOW)
        self.assertEqual(inv["schedule_invalid_count"], 1)
        self.assertFalse(inv["robots"][0]["rooms"][0]["schedule_effective_enabled"])
        inv = inventory()
        inv["robots"][0]["rooms"].append(dict(inv["robots"][0]["rooms"][0], key="other"))
        self.assertEqual(schedule_candidates(inv), {})

    def test_new_and_missing(self):
        inv = inventory()
        room = inv["robots"][0]["rooms"][0]
        room["schedule_status"] = "migration_pending"
        apply_management(inv, {}, {}, NOW)
        self.assertEqual(room["schedule_sync_status"], "mapping_pending")
        self.assertEqual(len(inv["schedule_new_native_targets"]), 1)

    def test_spring_forward_skip_nonexistent(self):
        week = empty()
        week["sunday"] = [{"from":"02:30:00","to":"02:31:00"}]
        now = datetime(2026,3,7,12,tzinfo=ZoneInfo("America/New_York"))
        # March 8 skips 02:30; next week is outside the eight calendar days.
        self.assertIsNone(next_start(normalize_week(week), now))

    def test_end_midnight(self):
        week = empty()
        week["monday"] = [{"from":time(23), "to":time.max}]
        self.assertEqual(normalize_week(week)["monday"][0]["to"], "24:00:00")
