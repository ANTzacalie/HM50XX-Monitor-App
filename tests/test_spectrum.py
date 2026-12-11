import unittest
import tkinter as tk
from types import SimpleNamespace
from unittest.mock import Mock, patch

from hameg_studio.display import SpectrumDisplay
from hameg_studio.profiles import PROFILES
from hameg_studio.protocol import Trace
from hameg_studio.spectrum import RFLevel, TraceMarkers, spectrum_from_trace
from hameg_studio.theme import PALETTES


class MarkerLevelTests(unittest.TestCase):
    def test_equivalent_rf_units_at_50_ohms(self):
        for dbm, mw, mv, dbuv in (
            (0, 1, 223.60679775, 106.98970004),
            (-30, 0.001, 7.07106781, 76.98970004),
            (-100, 1e-10, 0.002236068, 6.98970004),
            (10, 10, 707.10678119, 116.98970004),
        ):
            with self.subTest(dbm=dbm):
                level = RFLevel.from_dbm(dbm)
                self.assertAlmostEqual(level.milliwatts, mw, places=12)
                self.assertAlmostEqual(level.millivolts_rms, mv, places=8)
                self.assertAlmostEqual(level.db_microvolts, dbuv, places=8)

    def test_hm5530_reference_units_give_the_same_marker_power(self):
        trace = Trace((204, 229, 204), 50)
        profile = PROFILES["HM5530"]
        for unit, reply in enumerate(("RL-10.0", "RL+37.0", "RL+97.0")):
            reference = profile.parse_reply("rl", reply, level_unit=unit)
            spectrum = spectrum_from_trace(trace, {"sp": 20, "vm": 3, "db": 10, "rl": reference})
            self.assertEqual(spectrum.frequency(1), 50)
            self.assertEqual(RFLevel.from_dbm(spectrum.level(1)).milliwatts, 0.1)
            self.assertEqual(spectrum.level(0), -20)

    def test_relative_or_unknown_scales_have_no_absolute_power(self):
        trace = Trace((204, 229, 204), 50)
        for settings in ({"vm": 1}, {"vm": 2}, {"vm": None}, {"db": None}, {"rl": None}):
            state = {"vm": 0, "sp": 20, "rl": -10, "db": 5} | settings
            self.assertIsNone(spectrum_from_trace(trace, state).level(1))

    def test_out_of_range_reference_cannot_be_used_for_conversions(self):
        with self.assertRaises(ValueError):
            PROFILES["HM5014-2"].parse_reply("rl", "RL99999")


class DisplayUpdateTests(unittest.TestCase):
    def test_marker_updates_reuse_trace_and_new_frames_keep_graticule(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        markers = TraceMarkers([1, 0])
        changed = Mock()
        plot = SpectrumDisplay(root, PALETTES["dark"], str, markers, changed)
        state = {"vm": 0, "sp": 20, "db": 10, "rl": 0}
        first = spectrum_from_trace(Trace((204, 229, 204), 50), state)
        second = spectrum_from_trace(Trace((204, 214, 204), 50), state)
        with patch.object(plot, "winfo_width", return_value=650), patch.object(
            plot, "winfo_height", return_value=340
        ):
            plot.show(first)
            trace = plot.find_withtag("trace")
            labels = {item for item in plot.find_all() if plot.type(item) == "text"}
            plot.move_marker(1)
            self.assertEqual(markers.positions, [2, 0])
            self.assertEqual(plot.find_withtag("trace"), trace)
            changed.assert_called_once_with()
            self.assertEqual(len(plot.find_withtag("markers")), 4)

            old_trace_points = plot.coords("trace")
            plot.show(second)
            self.assertTrue(labels.issubset(plot.find_all()))
            self.assertNotEqual(plot.coords("trace"), old_trace_points)
            self.assertEqual(markers.positions, [2, 0])
            self.assertEqual(len(plot.find_withtag("markers")), 4)

            left, top, _, _ = plot.bounds
            with patch.object(plot, "winfo_height", return_value=50):
                plot.draw()
                self.assertIsNone(plot.bounds)
                plot.place_marker(SimpleNamespace(x=left, y=top))
                self.assertEqual(markers.positions, [2, 0])
            plot.draw()
            self.assertIsNotNone(plot.bounds)
            self.assertEqual(len(plot.find_withtag("markers")), 4)
