"""Standalone tests: python -m unittest discover -s tests."""
import pathlib
import runpy
import unittest

model = runpy.run_path(str(pathlib.Path(__file__).resolve().parents[1] /
    "custom_components/roomba_cleaning/model.py"))


class DiscoveryModelTests(unittest.TestCase):
    def test_room_options(self):
        self.assertEqual(model["classify_options"](["Two Passes", "Don't Clean", "One Pass"]), "room")

    def test_unrelated_options(self):
        self.assertEqual(model["classify_options"](["Eco", "Boost"]), "other")

    def test_missing_options(self):
        self.assertEqual(model["classify_options"](None), "unresolved")
        self.assertEqual(model["classify_options"]([]), "unresolved")

    def test_stable_identity(self):
        key = model["stable_key"]
        self.assertEqual(key("entry", "region"), key("entry", "region"))
        self.assertNotEqual(key("entry", "region"), key("other", "region"))
        self.assertNotEqual(key("entry", "region"), key("entry", "other"))

    def test_schedule_marker_survives_display_name_change(self):
        key = "a" * 64
        marker = model["schedule_marker"](key)
        self.assertEqual(marker, "rcm_" + "a" * 20)
        self.assertTrue(model["matches_schedule_id"]("kitchen_schedule_" + marker, key))
        self.assertTrue(model["matches_schedule_id"]("kitchen_schedule_" + marker + "_2", key))
        self.assertFalse(model["matches_schedule_id"]("kitchen_schedule_" + marker + "_extra", key))
        self.assertFalse(model["matches_schedule_id"]("kitchen_schedule", key))


    def test_plus_room_identity(self):
        normal = model["normalize_plus_rooms"]
        a = {"id": "2", "name": "Kitchen", "map_id": "map-a"}
        rows, errors = normal({"rooms": [a, dict(a, map_id="map-b")]}, "robot-a", True)
        self.assertFalse(errors)
        self.assertEqual(len(rows), 2)
        self.assertNotEqual(rows[0]["key"], rows[1]["key"])
        renamed, _ = normal({"rooms": [dict(a, name="New Kitchen")]}, "robot-a", True)
        original, _ = normal({"rooms": [a]}, "robot-a", True)
        self.assertEqual(renamed[0]["key"], original[0]["key"])
        self.assertFalse(original[0]["provision_allowed"])

    def test_plus_bad_identity(self):
        normal = model["normalize_plus_rooms"]
        a = {"id": "2", "name": "Kitchen", "map_id": "map-a"}
        rows, errors = normal({"rooms": [a, a, dict(a, map_id=None)]}, "robot", True)
        self.assertEqual(rows, [])
        self.assertEqual(len(errors), 3)
