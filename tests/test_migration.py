"""Standalone tests for explicit mapping and nonmutating reconciliation."""
import pathlib
import sys
import types
import unittest

root = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "roomba_cleaning"
package = types.ModuleType("rcm_test")
package.__path__ = [str(root)]
sys.modules["rcm_test"] = package
from rcm_test.migration import reconcile, validate_mappings

OLD = "a" * 64
NEW = "b" * 64
OTHER = "c" * 64
ENTITY = "select.legacy_room"


def inventory(*, native=True, available=True):
    room = {"key": NEW, "name": "Kitchen", "available": available,
            "identity_status": "native" if native else "provisional",
            "schedule_status": "migration_pending", "provision_allowed": False}
    return {"robots": [{"provider": "roomba_plus", "name": "Rosie",
                        "available": True, "rooms": [room]}]}


def request(old=OLD, new=NEW, entity=ENTITY):
    return {"legacy_key": old, "target_key": new, "legacy_entity_id": entity}


class MigrationTests(unittest.TestCase):
    def test_validate_idempotent(self):
        stored = validate_mappings([request()], {}, inventory())
        self.assertEqual(validate_mappings([request()], stored, inventory()), stored)
        self.assertEqual(stored[OLD]["target_key"], NEW)

    def test_reject_unavailable_or_provisional(self):
        for inv in (inventory(native=False), inventory(available=False)):
            with self.assertRaises(ValueError):
                validate_mappings([request()], {}, inv)

    def test_reject_missing_duplicate_and_reassignment(self):
        for rows in ([request(new=OTHER)], [request(), request()],
                     [request(), request(old=OTHER, entity="select.other")]):
            with self.assertRaises(ValueError):
                validate_mappings(rows, {}, inventory())
        stored = validate_mappings([request()], {}, inventory())
        with self.assertRaises(ValueError):
            validate_mappings([request(entity="select.changed")], stored, inventory())

    def test_reject_marker_collision(self):
        with self.assertRaises(ValueError):
            validate_mappings([request(old=NEW[:20] + "d" * 44)], {}, inventory())

    def test_existing_marker_and_native_marker(self):
        stored = validate_mappings([request()], {}, inventory())
        for key in (OLD, NEW):
            inv = inventory()
            candidate = {"storage_id": "kitchen_schedule_rcm_" + key[:20],
                         "entity_id": "schedule.kitchen", "disabled": False}
            self.assertEqual(reconcile(inv, stored, [candidate]), {candidate["storage_id"]})
            room = inv["robots"][0]["rooms"][0]
            self.assertEqual(room["schedule_status"], "migration_linked")
            self.assertEqual(room["legacy_key"], OLD)
            self.assertFalse(room["provision_allowed"])

    def test_duplicate_helpers_flagged_and_orphan_retained(self):
        stored = validate_mappings([request()], {}, inventory())
        inv = inventory()
        candidates = [{"storage_id": "room_rcm_" + key[:20]} for key in (OLD, NEW)]
        self.assertEqual(reconcile(inv, stored, candidates), set())
        self.assertEqual(inv["robots"][0]["rooms"][0]["schedule_status"], "conflict")
        inv = {"robots": []}
        reconcile(inv, stored, [])
        self.assertEqual(inv["migration_orphaned_keys"], [OLD])

    def test_missing_helper(self):
        stored = validate_mappings([request()], {}, inventory())
        inv = inventory()
        reconcile(inv, stored, [])
        self.assertEqual(inv["robots"][0]["rooms"][0]["schedule_status"], "migration_missing")
        self.assertEqual(inv["migration_mapped_count"], 1)
