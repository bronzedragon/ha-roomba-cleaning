"""Schedule start timing, opt-in reservation, and commissioned group contracts."""
from datetime import datetime, timedelta
from pathlib import Path
import sys
import types
import unittest
from zoneinfo import ZoneInfo

root = Path(__file__).resolve().parents[1] / "custom_components" / "roomba_cleaning"
package = types.ModuleType("rcm_scheduler_model_test")
package.__path__ = [str(root)]
sys.modules[package.__name__] = package
from rcm_scheduler_model_test.scheduler_model import (
    due_starts, slot_key, append_slot, history_valid, HISTORY_LIMIT, room_group,
    within_deadline,
)

TZ = ZoneInfo("America/New_York")


def inventory(day="saturday", start="19:00:00"):
    target = {"schedule_sync_status": "configured",
              "schedule_week": {day: [{"from": start}]}}
    return {"robots": [{"provider": "roomba_plus", "rooms": [target, target]},
                       {"provider": "roomba_plus", "rooms": [target]}]}


class SchedulerTimingTests(unittest.TestCase):
    def setUp(self):
        self.start = datetime(2026, 12, 19, 19, tzinfo=TZ)
        self.after = self.start - timedelta(hours=1)

    def test_grouped_exact_start_and_grace(self):
        self.assertEqual(due_starts(inventory(), self.after, self.start, {}), [self.start])
        self.assertEqual(due_starts(inventory(), self.after, self.start + timedelta(seconds=10), {}), [self.start])
        self.assertEqual(due_starts(inventory(), self.after, self.start + timedelta(seconds=31), {}), [])

    def test_no_replay_after_restart_arming_or_control_change(self):
        self.assertEqual(due_starts(inventory(), self.start, self.start + timedelta(seconds=2), {}), [])
        self.assertEqual(due_starts(inventory(), self.start + timedelta(seconds=1),
                                   self.start + timedelta(seconds=2), {}), [])

    def test_not_before_start(self):
        self.assertEqual(due_starts(inventory(), self.after, self.start - timedelta(seconds=1), {}), [])

    def test_reserved_slot_is_not_replayed(self):
        key = slot_key(self.start)
        history = append_slot({}, {"slot": key, "groups": []})
        self.assertTrue(history_valid(history))
        self.assertEqual(due_starts(inventory(), self.after, self.start + timedelta(seconds=5), history), [])
        with self.assertRaises(ValueError):
            append_slot(history, {"slot": key, "groups": []})

    def test_bounded_history_keeps_new_record_even_after_clock_reversal(self):
        history = {str(i).zfill(5): {"slot": str(i).zfill(5), "groups": []} for i in range(HISTORY_LIMIT)}
        updated = append_slot(history, {"slot": "00000-earlier", "groups": []})
        self.assertEqual(len(updated), HISTORY_LIMIT)
        self.assertIn("00000-earlier", updated)

    def test_cross_midnight(self):
        start = datetime(2026, 12, 20, 0, tzinfo=TZ)
        self.assertEqual(due_starts(inventory("sunday", "00:00:00"), start - timedelta(seconds=5),
                                    start + timedelta(seconds=3), {}), [start])

    def test_dst_nonexistent_and_second_fold(self):
        spring = datetime(2026, 3, 8, 3, 0, tzinfo=TZ)
        self.assertEqual(due_starts(inventory("sunday", "02:59:59"),
                                   spring - timedelta(hours=2), spring, {}), [])
        fall = datetime(2026, 11, 1, 1, 30, tzinfo=TZ, fold=1)
        self.assertEqual(due_starts(inventory("sunday", "01:30:00"),
                                   fall - timedelta(hours=2), fall, {}), [])
        first = fall.replace(fold=0)
        self.assertEqual(due_starts(inventory("sunday", "01:30:00"),
                                   first - timedelta(seconds=10), first, {}), [first])

    def test_submission_deadline(self):
        self.assertTrue(within_deadline(self.start, self.start + timedelta(seconds=44)))
        self.assertFalse(within_deadline(self.start, self.start + timedelta(seconds=46)))
        self.assertFalse(within_deadline(self.start, self.start - timedelta(seconds=1)))


class GroupTests(unittest.TestCase):
    def test_commissioned_room_group(self):
        group = {"entity_id": "vacuum.rosie", "eligible_in_preview": True, "blockers": [],
                 "targets": [{"target_type": "room", "name": "Hall", "passes": 2, "blockers": []}],
                 "proposed_action": {"action": "roomba_plus.clean_room",
                                     "target": {"entity_id": "vacuum.rosie"},
                                     "data": {"room_name": ["Hall"], "two_pass": True}}}
        self.assertEqual(room_group({"groups": [group]}, group), group)
        group["targets"][0]["target_type"] = "zone"
        with self.assertRaises(ValueError):
            room_group({"groups": [group]}, group)
        group["targets"][0]["target_type"] = "room"
        group["targets"].append({"target_type": "room", "name": "Kitchen", "passes": 1})
        with self.assertRaises(ValueError):
            room_group({"groups": [group]}, group)


if __name__ == "__main__":
    unittest.main()
