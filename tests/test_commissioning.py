"""Pure live-commissioning safety gate tests."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import types
import unittest

root = Path(__file__).resolve().parents[1] / "custom_components" / "roomba_cleaning"
package = types.ModuleType("rcm_commission_test")
package.__path__ = [str(root)]
sys.modules[package.__name__] = package
from rcm_commission_test.commissioning import (
    legacy_gate, select_group, verify_observation, check_cooldown,
)

PLAN = {"automation_count": 2, "rows": [
    {"sources": [{"alias": "Clean Hall", "id": "1"}]},
    {"sources": [{"alias": "Clean Bath", "id": "2"}]},
]}
OBS = [
    {"entity_id": "automation.hall", "ids": {"1"}, "state": "off", "current": 0},
    {"entity_id": "automation.bath", "ids": {"2"}, "state": "off", "current": 0},
]
GROUP = {
    "eligible_in_preview": True, "blockers": [], "entity_id": "vacuum.test",
    "targets": [{"key": "a", "name": "Hall", "target_type": "room", "passes": 2,
                 "battery_above": 90, "blockers": []},
                {"key": "b", "name": "Bath", "target_type": "room", "passes": 2,
                 "battery_above": 95, "blockers": []}],
    "proposed_action": {"action": "roomba_plus.clean_room",
                        "target": {"entity_id": "vacuum.test"},
                        "data": {"room_name": ["Hall", "Bath"], "two_pass": True}},
}


class LegacyGateTests(unittest.TestCase):
    def test_off(self):
        self.assertTrue(legacy_gate(PLAN, OBS)["ready"])

    def test_enabled_or_running(self):
        for updates in ({"state": "on"}, {"current": 1}, {"state": "unavailable"}):
            obs = deepcopy(OBS)
            obs[0].update(updates)
            self.assertFalse(legacy_gate(PLAN, obs)["ready"])

    def test_missing_ambiguous(self):
        self.assertEqual(legacy_gate(PLAN, OBS[:1])["rows"][1]["status"], "missing")
        self.assertEqual(legacy_gate(PLAN, OBS + [OBS[0]])["rows"][0]["status"], "ambiguous")

    def test_missing_or_incomplete_plan(self):
        self.assertFalse(legacy_gate(None, OBS)["ready"])
        self.assertFalse(legacy_gate({**PLAN, "automation_count": 3}, OBS)["ready"])


class GroupTests(unittest.TestCase):
    def test_same_group_different_expected_order(self):
        self.assertEqual(select_group({"groups": [GROUP]}, "vacuum.test", ["Bath", "Hall"], 2), GROUP)

    def test_no_unexpected_room_passes_or_robot(self):
        for names, passes, robot in [(["Bath"], 2, "vacuum.test"),
                                     (["Hall", "Bath"], 1, "vacuum.test"),
                                     (["Hall", "Bath"], 2, "vacuum.other"),
                                     (["Hall", "Hall"], 2, "vacuum.test")]:
            with self.assertRaises(ValueError):
                select_group({"groups": [GROUP]}, robot, names, passes)

    def test_blocked_group(self):
        group = deepcopy(GROUP)
        group["blockers"] = ["master_disabled"]
        with self.assertRaises(ValueError):
            select_group({"groups": [group]}, "vacuum.test", ["Hall", "Bath"], 2)

    def test_reject_zone_or_unexpected_call(self):
        for edit in (lambda g: g["targets"][0].update(target_type="zone"),
                     lambda g: g["proposed_action"].update(action="vacuum.start"),
                     lambda g: g["proposed_action"]["target"].update(entity_id="vacuum.other"),
                     lambda g: g["proposed_action"]["data"].update(two_pass=False)):
            group = deepcopy(GROUP)
            edit(group)
            with self.assertRaises(ValueError):
                select_group({"groups": [group]}, "vacuum.test", ["Hall", "Bath"], 2)

    def test_observe_battery_and_docked(self):
        verify_observation(GROUP, {"vacuum_state": "docked", "battery": {"status": "ok", "value": 96}})
        for status, value, state in [("ok", 95, "docked"), ("ok", 100, "cleaning"),
                                     ("conflict", None, "docked"), ("unknown", None, "docked")]:
            with self.assertRaises(ValueError):
                verify_observation(GROUP, {"vacuum_state": state, "battery": {"status": status, "value": value}})

    def test_cooldown(self):
        now = datetime(2026, 12, 18, 21, tzinfo=timezone.utc)
        record = {"r": {"attempted_at": now.isoformat()}}
        with self.assertRaises(ValueError):
            check_cooldown(record, "r", now + timedelta(seconds=299))
        check_cooldown(record, "r", now + timedelta(seconds=300))
        check_cooldown(record, "other", now)
        with self.assertRaises(ValueError):
            check_cooldown({"r": {}}, "r", now)


if __name__ == "__main__":
    unittest.main()
