"""Standalone tests for helper gating and resource planning."""
import pathlib
import sys
import types
import unittest

root = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "roomba_cleaning"
package = types.ModuleType("rcm_provision_test")
package.__path__ = [str(root)]
sys.modules[package.__name__] = package
from rcm_provision_test.provisioning import apply_gate
from rcm_provision_test.resources import resource_plan, PATH

OLD = "rcm_" + "a"*20
NEW = "rcm_" + "b"*20


def inventory():
    room = {"available": True, "identity_status": "native", "legacy_key": "a"*64,
            "schedule_marker": OLD, "native_schedule_marker": NEW,
            "schedule_status": "migration_missing"}
    return {"robots": [{"provider": "roomba_plus", "available": True,
                        "unresolved_selectors": [], "rooms": [room]}],
            "migration_mapping_count": 1, "migration_orphaned_keys": []}


class ProvisionTests(unittest.TestCase):
    def test_complete(self):
        inv = inventory()
        apply_gate(inv, [])
        room = inv["robots"][0]["rooms"][0]
        self.assertFalse(inv["schedule_provisioning_paused"])
        self.assertTrue(room["provision_allowed"])
        self.assertEqual(room["creation_marker"], NEW)
        self.assertFalse(inv["cleaning_execution_enabled"])

    def test_incomplete(self):
        for change in ({"available": False}, {"identity_status": "provisional"},
                       {"schedule_status": "migration_pending"}, {"schedule_status": "conflict"}):
            inv = inventory()
            room = inv["robots"][0]["rooms"][0]
            room.update(change)
            apply_gate(inv, [])
            self.assertTrue(inv["schedule_provisioning_paused"])
            self.assertFalse(room["provision_allowed"])

    def test_linked_is_not_created(self):
        inv = inventory()
        room = inv["robots"][0]["rooms"][0]
        room["schedule_status"] = "migration_linked"
        apply_gate(inv, [])
        self.assertFalse(inv["schedule_provisioning_paused"])
        self.assertFalse(room["provision_allowed"])

    def test_orphan(self):
        inv = inventory()
        inv["migration_orphaned_keys"] = ["c"*64]
        candidate = {"storage_id": "old_rcm_" + "c"*20}
        apply_gate(inv, [candidate])
        self.assertTrue(inv["schedule_provisioning_paused"])
        self.assertEqual(inv["schedule_orphan_candidates"], [candidate])

    def test_collision(self):
        inv = inventory()
        rooms = inv["robots"][0]["rooms"]
        rooms.append(dict(rooms[0]))
        apply_gate(inv, [])
        self.assertEqual(inv["schedule_provisioning_reason"], "schedule_conflict")

    def test_resource_create_update_and_noop(self):
        self.assertEqual(resource_plan([], "0.2.5")[0], "create")
        old = {"url": PATH+"?v=0.2.4", "id": "abc", "type": "module"}
        self.assertEqual(resource_plan([old], "0.2.5"),
                         ("update", ("abc", {"url": PATH+"?v=0.2.5", "res_type": "module"})))
        self.assertEqual(resource_plan([dict(old, url=PATH+"?v=0.2.5")], "0.2.5")[0], "current")

    def test_resource_conflict_and_duplicate(self):
        row = {"url": PATH, "id": "abc", "type": "module"}
        self.assertEqual(resource_plan([row, row], "0.2.5")[0], "duplicate_resources")
        self.assertEqual(resource_plan([dict(row, type="css")], "0.2.5")[0], "resource_conflict")
        self.assertEqual(resource_plan([dict(row, url="https://example.org"+PATH)], "0.2.5")[0], "create")
