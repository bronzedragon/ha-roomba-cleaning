"""Dry-run planning regression tests; deliberately no Home Assistant or network."""
from copy import deepcopy
from datetime import datetime
from pathlib import Path
import sys
import types
import unittest
from zoneinfo import ZoneInfo

root = Path(__file__).resolve().parents[1] / "custom_components" / "roomba_cleaning"
package = types.ModuleType("rcm_preview_tests")
package.__path__ = [str(root)]
sys.modules[package.__name__] = package
from rcm_preview_tests.execution_preview import build_preview, parse_at, resolve_battery

TZ = ZoneInfo("America/New_York")
AT = parse_at("2026-12-19T19:00:00-05:00", TZ)
SERVICES = {"clean_room": True, "clean_zone": True}


def target(name, rid, kind="room", passes=2):
    return {"key": name, "name": name, "target_type": kind, "region_id": str(rid),
            "map_id": "map", "available": True, "identity_status": "native",
            "schedule_enabled": True, "schedule_sync_status": "configured",
            "schedule_week": {"saturday": [{"from": "19:00:00", "to": "19:01:00",
                                           "effective_passes": passes,
                                           "effective_battery_above": 90}]}}


def robot(key, rooms):
    return {"key": key, "name": key, "entity_id": "vacuum." + key,
            "available": True, "provider": "roomba_plus", "discovery_status": "ok",
            "schedule_enabled": True, "rooms": rooms}


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.inv = {"schedule_master_enabled": True, "schedule_sync_status": "complete",
                    "robots": [robot("up", [target("Hallway", 3), target("Guest Bathroom", 9)]),
                               robot("down", [target("Office", 4)])]}
        self.obs = {k: {"vacuum_state": "docked", "battery": resolve_battery({"sensor.battery": 100})}
                    for k in ("up", "down")}

    def preview(self, at=AT, services=SERVICES):
        return build_preview(self.inv, at, AT, self.obs, services)

    def test_two_robots_coalesce(self):
        result = self.preview()
        self.assertEqual(result["due_targets"], 3)
        self.assertEqual(result["group_count"], 2)
        self.assertEqual(result["commands_sent"], 0)
        self.assertFalse(result["cleaning_execution_enabled"])
        self.assertTrue(result["groups"][0]["eligible_in_preview"])
        self.assertEqual(result["groups"][0]["proposed_action"]["data"],
                         {"room_name": ["Guest Bathroom", "Hallway"], "two_pass": True})

    def test_master_disabled_still_previews(self):
        self.inv["schedule_master_enabled"] = False
        row = self.preview()["groups"][0]
        self.assertIn("master_disabled", row["blockers"])
        self.assertIsNotNone(row["proposed_action"])
        self.assertFalse(row["eligible_in_preview"])

    def test_exact_start_only(self):
        self.assertEqual(self.preview(AT.replace(second=30))["due_targets"], 0)

    def test_target_disabled(self):
        self.inv["robots"][0]["rooms"][0]["schedule_enabled"] = False
        result = self.preview()
        self.assertEqual(len(result["skipped_targets"]), 1)
        self.assertEqual(result["groups"][0]["proposed_action"]["data"]["room_name"], ["Guest Bathroom"])

    def test_battery_exclusive_and_busy(self):
        self.obs["up"] = {"vacuum_state": "cleaning", "battery": resolve_battery({"sensor.battery": 90})}
        row = self.preview()["groups"][0]
        self.assertIn("robot_not_docked", row["blockers"])
        self.assertIn("battery_not_above_threshold", row["targets"][0]["blockers"])

    def test_unknown_conflicting_batteries(self):
        self.assertEqual(resolve_battery({"a": "unknown", "b": False})["status"], "unknown")
        self.assertEqual(resolve_battery({"a": 91, "b": 92})["status"], "conflict")
        self.assertEqual(resolve_battery({"a": "91", "b": 91.0})["value"], 91)
        self.assertEqual(resolve_battery({"a": "nan", "b": 101})["status"], "unknown")

    def test_mixed_passes(self):
        self.inv["robots"][0]["rooms"][0]["schedule_week"]["saturday"][0]["effective_passes"] = 1
        data = self.preview()["groups"][0]["proposed_action"]["data"]
        self.assertEqual(data["room_passes"], [{"name": "Guest Bathroom", "two_pass": True},
                                             {"name": "Hallway", "two_pass": False}])

    def test_zone_id_zero(self):
        self.inv["robots"][0]["rooms"] = [target("Sink", 0, "zone")]
        self.assertEqual(self.preview()["groups"][0]["proposed_action"]["data"],
                         {"zone_id": ["0"], "two_pass": True})

    def test_conflicts_refuse_action(self):
        original = deepcopy(self.inv)
        for edit, reason in [
            (lambda rs: rs[1].update(map_id="other"), "multiple_or_missing_maps"),
            (lambda rs: rs[1].update(target_type="zone"), "mixed_or_unknown_target_types"),
            (lambda rs: rs[1].update(name="Hallway"), "ambiguous_room_names"),
            (lambda rs: rs[1].update(region_id="3"), "ambiguous_region_ids"),
        ]:
            self.inv = deepcopy(original)
            edit(self.inv["robots"][0]["rooms"])
            row = self.preview()["groups"][0]
            self.assertIsNone(row["proposed_action"])
            self.assertIn(reason, row["blockers"])

    def test_unsynced_blocks_other_robot(self):
        self.inv["robots"][1]["rooms"][0]["schedule_sync_status"] = "missing_helper"
        result = self.preview()
        self.assertIn("schedule_sync_incomplete", result["groups"][0]["blockers"])
        self.assertEqual(len(result["unsynced_targets"]), 1)

    def test_missing_service(self):
        self.assertIn("provider_action_unavailable", self.preview(services={})["groups"][0]["blockers"])

    def test_offset_and_dst(self):
        self.assertEqual(parse_at("2026-12-20T00:00:00+00:00", TZ), AT)
        with self.assertRaises(ValueError):
            parse_at("2026-12-19T19:00:00", TZ)
        self.assertEqual(parse_at("2026-11-01T01:30:00-05:00", TZ).fold, 1)


if __name__ == "__main__":
    unittest.main()
