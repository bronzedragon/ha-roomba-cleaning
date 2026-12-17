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


    def test_plus_zone_inventory(self):
        attrs = {
            "pmap_id": "map-a", "options": ["Kitchen", "Sink & Stove", "Toilet "],
            "segment_type": {"Kitchen": "room", "Sink & Stove": "zone", "Toilet ": "zone"},
            "zone_room": {"Sink & Stove": "Kitchen"}, "zone_count": 2,
            "region_id": "8", "keepout_zone_count": 1,
        }
        selector = {"entity_id": "select.cloud_zone", "attributes": attrs, "available": True}
        rows, issues = model["normalize_plus_zones"]([selector], "robot", True)
        self.assertFalse(issues)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["parent_room"], "Kitchen")
        self.assertEqual(rows[1]["name"], "Toilet")
        self.assertEqual(rows[1]["provider_name"], "Toilet ")
        self.assertTrue(all(r["region_id"] is None for r in rows))
        self.assertTrue(all(not r["provision_allowed"] for r in rows))
        self.assertTrue(all(r["identity_status"] == "provisional" for r in rows))

    def test_plus_zone_collision(self):
        attrs = {"pmap_id": "map", "options": ["Sink", "Sink "],
                 "segment_type": {"Sink": "zone", "Sink ": "zone"}, "zone_count": 2}
        selector = {"entity_id": "select.zone", "attributes": attrs, "available": True}
        rows, issues = model["normalize_plus_zones"]([selector], "robot", True)
        self.assertEqual(rows, [])
        self.assertEqual(len(issues), 2)

    def test_plus_zone_keys_are_robot_and_map_scoped(self):
        normalize = model["normalize_plus_zones"]
        attrs = {"pmap_id": "map-a", "options": ["Sink"], "segment_type": {"Sink": "zone"}}
        a = {"entity_id": "select.zone", "attributes": attrs, "available": True}
        b = dict(a, attributes=dict(attrs, pmap_id="map-b"))
        rows, issues = normalize([a, b], "robot-a", True)
        self.assertFalse(issues)
        self.assertEqual(len({r["key"] for r in rows}), 2)
        other, _ = normalize([a], "robot-b", True)
        self.assertNotIn(other[0]["key"], {r["key"] for r in rows})


    def test_native_zone_resolution_and_rename(self):
        resolve = model["resolve_native_zones"]
        row = {"map_id": "map", "provider_name": "Sink ", "name": "Sink",
               "key": "provisional", "region_id": None, "identity_status": "provisional",
               "provision_allowed": False}
        cache = [{"map_id": "map", "name": "Sink ", "id": "12", "type": "zid"}]
        rows, issues = resolve([row], "robot", cache)
        self.assertFalse(issues)
        self.assertEqual(rows[0]["region_id"], "12")
        self.assertEqual(rows[0]["provisional_key"], "provisional")
        self.assertEqual(rows[0]["identity_status"], "native")
        self.assertFalse(rows[0]["provision_allowed"])
        self.assertEqual(row["region_id"], None)
        renamed, _ = resolve([dict(row, provider_name="New Sink")], "robot",
                             [dict(cache[0], name="New Sink")])
        self.assertEqual(rows[0]["key"], renamed[0]["key"])
        import json
        self.assertNotEqual(rows[0]["key"], model["stable_key"](
            "robot", json.dumps(["map", "12"], separators=(",", ":"))))

    def test_native_zone_rejects_wrong_map_kind_and_ambiguity(self):
        resolve = model["resolve_native_zones"]
        row = {"map_id": "map", "provider_name": "Sink", "name": "Sink",
               "key": "provisional", "region_id": None, "identity_status": "provisional"}
        good = {"map_id": "map", "name": "Sink", "id": "2", "type": "zid"}
        for cached in ([], [dict(good, map_id="other")], [dict(good, type="rid")],
                       [good, dict(good, id="3")], [good, dict(good, name="Other")],
                       [dict(good, name="Sink ")], [dict(good, id=True)]):
            rows, issues = resolve([row], "robot", cached)
            self.assertTrue(issues)
            self.assertIsNone(rows[0]["region_id"])
            self.assertEqual(rows[0]["key"], "provisional")
