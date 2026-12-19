"""Standalone parser tests for strict legacy routine imports."""
import pathlib
import runpy
import unittest
from copy import deepcopy

module = runpy.run_path(str(pathlib.Path(__file__).resolve().parents[1] /
                            "custom_components/roomba_cleaning/automation_import.py"))
build = module["build_plan"]

NEW = "vacuum.new"
OLD = "vacuum.old"
SEL = "select.old_kitchen"
BATT = "sensor.old_battery"
BINDINGS = {NEW: {"vacuum_entity_id": OLD, "battery_entity_id": BATT,
                  "device_id": "device", "battery_registry_id": "registry"}}


def inventory():
    return {"schedule_provisioning_paused": False, "robots": [{
        "provider": "roomba_plus", "entity_id": NEW, "name": "Rosie",
        "rooms": [{"key": "key", "legacy_entity_id": SEL, "available": True,
                   "identity_status": "native", "name": "Kitchen",
                   "schedule_status": "migration_linked",
                   "schedule_candidates": [{"entity_id": "schedule.kitchen", "storage_id": "storage", "disabled": False}]}]}]}


def automation():
    return {"id":"1", "alias":"Clean Kitchen", "description":"", "mode":"single",
            "triggers":[{"trigger":"time", "at":"09:00:00", "weekday":["mon","fri"]}],
            "conditions":[{"condition":"numeric_state", "entity_id":BATT, "above":90}],
            "actions":[
                {"action":"select.select_option","target":{"entity_id":SEL},"data":{"option":"Two Passes"}},
                {"action":"vacuum.start","target":{"entity_id":OLD},"data":{}},
                {"action":"select.select_option","target":{"entity_id":SEL},"data":{"option":"Don't Clean"}}
            ]}


class ImportTests(unittest.TestCase):
    def test_numeric(self):
        plan = build([automation()], BINDINGS, inventory())
        self.assertEqual(plan["block_count"], 2)
        block = plan["rows"][0]["days"]["monday"][0]
        self.assertEqual(block, {"from":"09:00:00","to":"09:01:00",
                                 "data":{"rcm_passes":2,"rcm_battery_above":90,"rcm_source_id":"1"}})
        self.assertEqual(plan["rows"][0]["days"]["tuesday"], [])
        self.assertEqual(plan, build([automation()], BINDINGS, inventory()))

    def test_device(self):
        item = automation()
        item["conditions"] = [{"condition":"device","type":"is_value","domain":"sensor",
                               "device_id":"device","entity_id":"registry","above":90}]
        item["actions"][1]["target"] = {"device_id":"device"}
        self.assertEqual(build([item], BINDINGS, inventory())["helper_count"], 1)

    def test_wrong_vacuum_and_battery_rejected(self):
        for key in ("vacuum_entity_id","battery_entity_id"):
            bindings = deepcopy(BINDINGS)
            bindings[NEW][key] = "wrong"
            with self.assertRaises(ValueError):
                build([automation()], bindings, inventory())

    def test_unmapped_disabled_and_unavailable_rejected(self):
        for change in ({"legacy_entity_id":"other"}, {"available":False},
                       {"schedule_status":"conflict"}, {"schedule_candidates":[]},
                       {"identity_status":"provisional"}):
            inv = inventory()
            inv["robots"][0]["rooms"][0].update(change)
            with self.assertRaises(ValueError):
                build([automation()], BINDINGS, inv)

    def test_reject_overlap_or_duplicate(self):
        item = automation()
        another = deepcopy(item)
        another["id"] = "2"
        with self.assertRaises(ValueError):
            build([item, another], BINDINGS, inventory())
        with self.assertRaises(ValueError):
            build([item, item], BINDINGS, inventory())

    def test_unsupported_actions_rejected(self):
        item = automation()
        item["actions"][2]["data"]["option"] = "One Pass"
        with self.assertRaises(ValueError):
            build([item], BINDINGS, inventory())
