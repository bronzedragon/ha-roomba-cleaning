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
