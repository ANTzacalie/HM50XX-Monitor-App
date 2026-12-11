"""Exercise the desktop first-run path through a simulated serial port."""

import time
import tkinter as tk
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from serial.tools.list_ports_common import ListPortInfo

from hameg_studio import APP_NAME
from hameg_studio.app import SpectrumStudio
from hameg_studio.preferences import Preferences
from hameg_studio.protocol import ProtocolTimeout, Trace
from test_protocol import SimulatedPort, trace_frame


class DesktopWorkflowTests(unittest.TestCase):
    def wait_until(self, condition, *, timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.root.update()
            if self.callback_errors:
                self.fail(str(self.callback_errors))
            if condition():
                return
            time.sleep(0.01)
        self.fail(f"Timed out. Last application status: {self.app.message}")

    def start_app(self, model):
        self.root = tk.Tk()
        self.root.withdraw()
        self.callback_errors = []
        self.root.report_callback_exception = lambda _type, error, _trace: self.callback_errors.append(error)
        self.app = SpectrumStudio(self.root, preferences=Preferences(model=model))
        self.wait_until(lambda: self.app.future is None)

    def stop_app(self):
        self.app.close()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                self.root.update()
                self.root.winfo_exists()
            except tk.TclError:
                return
            time.sleep(0.01)
        self.fail("Application did not shut down")

    def test_scan_connect_capture_and_control_rf_on_both_models(self):
        for model, level, payload in (
            ("HM5014-2", "-25,2", b"#tl-25.2\r"),
            ("HM5530", "-6.2", b"#tl-06.2\r"),
        ):
            with self.subTest(model=model):
                self.exercise_first_run(model, level, payload)

    def test_axis_units_and_marker_on_zero_span_and_relative_traces(self):
        with patch("hameg_studio.app.list_ports.comports", return_value=[]), patch.object(Preferences, "save"):
            self.start_app("HM5014-2")
            try:
                plot = self.app.plot
                trace = Trace((204, 229, 204), 48)
                state = {"vm": 3, "cf": 48, "sp": 0, "rl": 0, "db": 10, "uc": 1}
                self.app.trace_received(trace, state)
                self.app.peak_button.invoke()
                _, readout, units = self.app.marker_cards[0]
                self.assertIn("CF 48.000 MHz", readout.cget("text"))
                self.assertIn("50.0%", readout.cget("text"))
                self.assertIn("UNCAL", units.cget("text"))
                with patch.object(plot, "winfo_width", return_value=650), patch.object(plot, "winfo_height", return_value=340):
                    for unit, tick in (("mW", "0.1"), ("mV RMS", "70.7"), ("dBµV", "97.0"), ("dBm", "-10")):
                        self.app.unit_box.set(unit)
                        self.app.change_axis_unit()
                        labels = {plot.itemcget(item, "text") for item in plot.find_all() if plot.type(item) == "text"}
                        self.assertIn(tick, labels)
                        self.assertIn(unit, labels)
                        self.assertEqual(self.app.preferences.axis_unit, unit)
                        self.assertEqual(self.app.spectrum.samples, trace.samples)
                    self.app.trace_received(trace, state | {"vm": 2})
                    self.assertIn("— dBm", readout.cget("text"))
                    self.assertNotIn("mW", units.cget("text"))
                    labels = {plot.itemcget(item, "text") for item in plot.find_all() if plot.type(item) == "text"}
                    self.assertIn("dB from top", labels)
                    self.assertNotIn("dBm", labels)
            finally:
                self.stop_app()

    def test_axis_preference_defaults_and_round_trips(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            for content in ('{"axis_unit":"invalid"}', '{"theme":"light"}'):
                path.write_text(content)
                self.assertEqual(Preferences.load(path).axis_unit, "dBm")
            Preferences(axis_unit="mW").save(path)
            self.assertEqual(Preferences.load(path).axis_unit, "mW")

    def test_two_markers_on_desktop_with_settings_resize_and_sweep_changes(self):
        with patch("hameg_studio.app.list_ports.comports", return_value=[]), patch.object(Preferences, "save"):
            self.start_app("HM5530")
            try:
                self.root.geometry("940x600")
                self.root.deiconify()
                app = self.app
                app.preferences.language = "ro"
                app.build()
                state = {"vm": 0, "cf": 50, "sp": 4, "rl": 0, "db": 10}
                trace = Trace((180, 204, 229, 179, 164), 50)
                app.trace_received(trace, state)
                self.root.update()
                plot = app.plot
                left, top, right, bottom = plot.bounds
                self.assertGreater(bottom - top, 40)
                plot.event_generate("<Button-1>", x=round(left + (right-left)/4), y=round((top+bottom)/2))
                self.assertEqual(app.markers.positions, [1, None])
                app.marker_buttons[1 - app.markers.active].invoke()
                self.root.update()
                self.root.update()
                yellow, red = app.marker_cards
                self.assertTrue(red[0].winfo_ismapped())
                self.assertEqual(red[0].winfo_rooty(), yellow[0].winfo_rooty())
                self.assertGreater(red[0].winfo_rootx(), yellow[0].winfo_rootx())
                self.assertEqual(red[1].cget("fg"), yellow[1].cget("fg"))
                self.assertIn("P2 = —", red[1].cget("text"))
                left, top, right, bottom = plot.bounds
                plot.event_generate("<Button-1>", x=right, y=round((top+bottom)/2))
                self.assertEqual(app.markers.positions, [1, 4])
                self.assertIn("BW = f2 − f1 = 3.000 MHz", app.bandwidth_label.cget("text"))
                self.assertTrue(app.clear_button.winfo_ismapped())
                self.assertGreaterEqual(app.peak_button.winfo_rootx(),
                                        app.marker_buttons[1].winfo_rootx() + app.marker_buttons[1].winfo_width())
                app.peak_button.invoke()
                self.assertEqual(app.markers.positions, [1, 2])
                self.assertIn("BW = f2 − f1 = 1.000 MHz", app.bandwidth_label.cget("text"))
                for unit, first, second in (
                    ("mW", "0.1", "1"), ("mV RMS", "70.7", "224"),
                    ("dBµV", "97.0", "107.0"), ("dBm", "-10.0", "+0.0"),
                ):
                    app.unit_box.set(unit)
                    app.unit_box.event_generate("<<ComboboxSelected>>")
                    self.assertIn(f"f1 = 49.000 MHz\nP1 = {first} {unit}", yellow[1].cget("text"))
                    self.assertIn(f"f2 = 50.000 MHz\nP2 = {second} {unit}", red[1].cget("text"))
                app.marker_left_button.invoke()
                self.assertIn("BW = f2 − f1 = 0.000 MHz", app.bandwidth_label.cget("text"))
                plot.focus_force()
                plot.event_generate("<KeyPress-Left>")
                self.root.update()
                self.assertEqual(app.markers.positions, [1, 0])
                self.assertIn("BW = f2 − f1 = -1.000 MHz", app.bandwidth_label.cget("text"))
                with patch("hameg_studio.app.monotonic", return_value=0.8):
                    app.update_marker_buttons()
                self.assertEqual(yellow[0].cget("highlightbackground"), app.colors["marker"])
                self.assertEqual(red[0].cget("highlightbackground"), app.colors["marker_red"])
                self.assertEqual(app.marker_buttons[1].cget("bg"), app.colors["marker_red_bright"])
                with patch("hameg_studio.app.webbrowser.open_new_tab", return_value=True) as browser:
                    self.assertEqual(app.github_button.cget("bg"), app.developer_credit.cget("bg"))
                    app.github_button.invoke()
                    browser.assert_called_once_with("https://github.com/ANTzacalie/HM50XX-Monitor-App")
                app.show_preferences()
                form = app.dialog.winfo_children()[0]
                form.grid_slaves(row=5, column=0)[0].invoke()
                form.grid_slaves(row=6, column=1)[0].current(3)  # white
                form.grid_slaves(row=12)[0].winfo_children()[-1].invoke()
                self.assertFalse(app.preferences.pulse_marker)
                self.assertEqual(app.preferences.trace_color, "white")
                app.toggle_theme()
                self.root.update()
                self.assertTrue(app.plot.outline_white)
                self.assertEqual(app.plot.itemcget("trace", "fill"), "#ffffff")
                self.assertEqual(app.markers.positions, [1, 0])
                self.assertEqual(app.marker_cards[1][0].cget("highlightbackground"), app.colors["marker_red"])
                app.marker_buttons[1 - app.markers.active].invoke()
                self.root.update()
                app.peak_button.invoke()
                self.assertEqual(app.markers.positions, [2, 0])
                app.trace_received(trace, state | {"sp": 0})
                self.assertIn("BW = f2 − f1 = —", app.bandwidth_label.cget("text"))
                app.trace_received(trace, state | {"vm": 2})
                self.assertIn("BW = f2 − f1 = —", app.bandwidth_label.cget("text"))
                app.clear_button.invoke()
                self.assertEqual(app.markers.positions, [None, 0])
                app.clear_connection()
                self.assertEqual(app.markers.positions, [None, None])
                self.assertFalse(app.marker_cards[1][0].winfo_manager())
            finally:
                self.stop_app()

    def test_six_spectrum_colors_on_light_and_dark_plots(self):
        with patch("hameg_studio.app.list_ports.comports", return_value=[]):
            self.start_app("HM5014-2")
            try:
                self.app.trace_received(Trace((204, 229, 204), 50), {"vm": 0, "sp": 1})
                for theme in ("light", "dark"):
                    strokes = set()
                    for color in ("default", "red", "yellow", "white", "blue", "brown"):
                        with self.subTest(theme=theme, color=color):
                            self.app.preferences.theme = theme
                            self.app.preferences.trace_color = color
                            self.app.build()
                            plot = self.app.plot
                            with patch.object(plot, "winfo_width", return_value=650), patch.object(plot, "winfo_height", return_value=340):
                                plot.draw()
                            strokes.add(plot.itemcget("trace", "fill"))
                    self.assertEqual(len(strokes), 6)
            finally:
                self.stop_app()

    def test_slow_port_refresh_leaves_tk_responsive(self):
        release_scan = Event()
        def delayed_scan():
            release_scan.wait(3)
            return [ListPortInfo("COM42")]

        with patch("hameg_studio.app.list_ports.comports", return_value=[]) as ports:
            self.start_app("HM5014-2")
            try:
                ports.side_effect = delayed_scan
                self.app.scan_button.invoke()
                self.root.after(20, release_scan.set)
                self.wait_until(lambda: self.app.port.get() == "COM42", timeout=1)
            finally:
                release_scan.set()
                self.stop_app()

    def test_dropped_link_reconnects_automatically_on_both_models(self):
        cases = (("HM5014-2", ProtocolTimeout("Silent analyzer"), False),
                 ("HM5530", OSError("USB adapter removed"), True))
        for model, error, live in cases:
            with self.subTest(model=model):
                first, second = SimulatedPort(model), SimulatedPort(model)
                with (
                    patch("hameg_studio.app.list_ports.comports", return_value=[ListPortInfo("COM42")]),
                    patch("hameg_studio.protocol.serial.Serial",
                          side_effect=[first, OSError("COM42 unavailable"), second]) as opened,
                    patch("hameg_studio.app.RECONNECT_DELAYS", (0.25, 0.25, 0.25)),
                    patch.object(Preferences, "save"),
                ):
                    self.start_app(first.model)
                    try:
                        app = self.app
                        app.connect_button.invoke()
                        self.wait_until(lambda: app.spectrum is not None)
                        if not live:
                            app.live_button.invoke()
                        with patch.object(app.analyzer, "read_state", side_effect=error):
                            for _ in range(3 if isinstance(error, ProtocolTimeout) else 1):
                                app.request_state()
                                self.wait_until(lambda: app.future is None)
                        self.assertFalse(first.is_open)
                        self.wait_until(lambda: app.message[0] == "reconnected")
                        self.assertEqual([call.kwargs["port"] for call in opened.call_args_list],
                                         ["COM42", "COM42", "COM42"])
                        self.assertEqual(second.writes[0], b"#hm\r")
                        self.assertNotIn(b"#tg1\r", second.writes)
                        self.assertFalse(app.lost_link)
                        self.assertEqual(app.live, live)
                        if live:
                            self.wait_until(lambda: app.spectrum is not None)
                        else:
                            self.assertIsNone(app.spectrum)
                            self.assertNotIn(b"#bm1\r", second.writes)
                    finally:
                        self.stop_app()

    def test_automatic_reconnect_stops_with_warning_if_port_is_missing_or_model_differs(self):
        for wrong_model in (False, True):
            with self.subTest(wrong_model=wrong_model):
                first = SimulatedPort("HM5014-2")
                replacement = SimulatedPort("HM5530", device_baud=4800)
                unavailable = [OSError("COM42 unavailable")] * 3
                attempts = [replacement] if wrong_model else unavailable
                with (
                    patch("hameg_studio.app.list_ports.comports", return_value=[ListPortInfo("COM42")]),
                    patch("hameg_studio.protocol.serial.Serial", side_effect=[first, *attempts]) as opened,
                    patch("hameg_studio.app.RECONNECT_DELAYS", (0.05, 0.05, 0.05)),
                    patch.object(Preferences, "save"),
                ):
                    self.start_app(first.model)
                    app = self.app
                    try:
                        app.connect_button.invoke()
                        self.wait_until(lambda: app.spectrum is not None)
                        with patch.object(app.analyzer, "read_state", side_effect=OSError("USB removed")):
                            app.request_state()
                            self.wait_until(lambda: app.message[0] == "reconnect_failed")
                        self.assertTrue(app.message[2])
                        self.assertIsNone(app.reconnect_plan)
                        self.assertIsNone(app.analyzer)
                        self.assertEqual(opened.call_count, 1 + len(attempts))
                        if wrong_model:
                            self.assertFalse(replacement.is_open)
                            self.assertEqual(replacement.writes, [b"#hm\r"])
                    finally:
                        self.stop_app()

    def test_removing_an_adapter_discards_a_queued_rf_command(self):
        device = SimulatedPort("HM5014-2")
        reading, unplug = Event(), Event()

        def delayed_status():
            reading.set()
            unplug.wait(3)
            raise OSError("USB adapter removed")

        with (
            patch("hameg_studio.app.list_ports.comports", return_value=[ListPortInfo("COM42")]),
            patch("hameg_studio.protocol.serial.Serial", return_value=device),
            patch.object(Preferences, "save"),
        ):
            self.start_app(device.model)
            app = self.app
            try:
                app.connect_button.invoke()
                self.wait_until(lambda: app.spectrum is not None)
                app.live_button.invoke()
                with patch.object(app.analyzer, "read_state", side_effect=delayed_status):
                    app.next_state = 0
                    self.wait_until(reading.is_set)
                    app.output_button.invoke()
                    self.assertEqual(app.pending_job[0], "working")
                    unplug.set()
                    self.wait_until(lambda: app.analyzer is None)
                self.assertIsNone(app.pending_job)
                self.assertNotIn(b"#tg1\r", device.writes)
                self.assertFalse(device.is_open)
            finally:
                unplug.set()
                self.stop_app()

    def test_disconnect_footer_reports_unconfirmed_release_on_both_models(self):
        for model in ("HM5014-2", "HM5530"):
            with self.subTest(model=model):
                device = SimulatedPort(model)
                with (
                    patch("hameg_studio.app.list_ports.comports", return_value=[ListPortInfo("COM42")]),
                    patch("hameg_studio.protocol.serial.Serial", return_value=device) as opened,
                    patch.object(Preferences, "save"),
                ):
                    self.start_app(model)
                    app = self.app
                    try:
                        app.connect_button.invoke()
                        self.wait_until(lambda: app.spectrum is not None)
                        device.ignored_queries.add("#kl")
                        app.connect_button.invoke()
                        self.wait_until(lambda: app.message[0] == "remote_release_failed")
                        self.assertFalse(device.is_open)
                        self.assertIsNone(app.reconnect_plan)
                        self.assertEqual(opened.call_count, 1)
                        self.assertEqual(device.writes.count(b"#kl0\r"), 1)
                    finally:
                        self.stop_app()

    def exercise_first_run(self, model, level, payload):
        device = SimulatedPort(model)
        if model == "HM5530":
            device.ignored_queries.add("#df")
        else:
            device.trace_reply = b"RD\r\n" + trace_frame()[:-1]
        with (
            patch("hameg_studio.app.list_ports.comports", return_value=[]) as ports,
            patch("hameg_studio.protocol.serial.Serial", return_value=device) as serial_port,
            patch.object(Preferences, "save"),
        ):
            self.start_app(model)
            try:
                self.assertEqual(self.root.title(), APP_NAME)
                self.assertTrue(self.app.connect_button.instate(("disabled",)))
                ports.return_value = [ListPortInfo("COM42")]
                self.app.scan_button.invoke()
                self.wait_until(lambda: self.app.port.get() == "COM42")
                self.assertEqual(self.app.port.get(), "COM42")
                self.app.connect_button.invoke()
                self.wait_until(lambda: self.app.spectrum is not None)
                self.app.live_button.invoke()
                self.assertEqual(serial_port.call_args.kwargs["port"], "COM42")
                self.assertEqual(self.app.spectrum.frequency(0), 400)
                self.assertEqual(len(self.app.spectrum.samples), 2001)
                self.assertEqual(self.app.instrument["tg"], 0)
                self.assertFalse(any(command.startswith((b"#br", b"#tg1")) for command in device.writes))
                if model == "HM5530":
                    self.assertNotIn("df", self.app.instrument)
                    self.assertIn("readbacks unavailable", self.app.footer_info.cget("text"))

                wire_before_marking = device.writes.copy()
                self.assertTrue(self.app.marker_left_button.instate(("disabled",)))
                self.assertTrue(self.app.marker_right_button.instate(("disabled",)))
                self.app.peak_button.invoke()
                _, status, units = self.app.marker_cards[0]
                peak = self.app.markers.positions[0]
                peak_readout = status.cget("text")
                self.assertIn("425.500 MHz", peak_readout)
                self.assertIn("+0.4 dBm", peak_readout)
                equivalents = units.cget("text")
                for value in ("1.1 mW", "234 mV RMS", "107.4 dBµV", "50 Ω"):
                    self.assertIn(value, equivalents)
                self.app.marker_right_button.invoke()
                self.assertEqual(self.app.markers.positions[0], peak + 1)
                self.assertNotEqual(status.cget("text"), peak_readout)
                self.app.marker_left_button.invoke()
                self.assertEqual(self.app.markers.positions[0], peak)
                self.assertEqual(status.cget("text"), peak_readout)
                self.app.plot.select_marker(0)
                self.assertTrue(self.app.marker_left_button.instate(("disabled",)))
                self.app.plot.select_marker(len(self.app.spectrum.samples) - 1)
                self.assertTrue(self.app.marker_right_button.instate(("disabled",)))
                self.app.clear_button.invoke()
                self.assertIsNone(self.app.markers.positions[0])
                self.assertIn("P1 = —", status.cget("text"))
                self.assertTrue(self.app.marker_left_button.instate(("disabled",)))
                self.assertTrue(self.app.marker_right_button.instate(("disabled",)))
                self.assertEqual(device.writes, wire_before_marking)

                original_trace = self.app.spectrum
                self.app.average_button.invoke()
                self.wait_until(self.app.average_active)
                self.assertFalse(self.app.live)
                averaged_samples = bytes([97] * 2001)
                device.trace_reply = trace_frame(samples=averaged_samples)
                self.app.capture_button.invoke()
                self.wait_until(lambda: self.app.spectrum.mode == 3)
                self.assertEqual(self.app.spectrum.samples, tuple(averaged_samples))
                self.assertNotEqual(self.app.spectrum.samples, original_trace.samples)
                self.app.average_button.invoke()
                self.wait_until(lambda: self.app.instrument.get("vm") == 0)
                self.assertFalse(self.app.average_active())
                prior_trace = self.app.spectrum
                wire_before = device.writes.copy()
                self.app.focus_button.invoke()
                self.app.intens_button.invoke()
                self.assertEqual((self.app.preferences.trace_focus, self.app.preferences.trace_intensity),
                                 ("sharp", 70))
                self.assertIs(self.app.spectrum, prior_trace)
                self.assertEqual(device.writes, wire_before)
                if model == "HM5014-2":
                    self.assertEqual(self.app.instrument.get("dm"), 0)
                    self.app.test_signal_button.invoke()
                    self.assertTrue(self.app.test_tune_button.instate(("!disabled",)))
                    self.app.test_tune_button.invoke()
                    self.wait_until(lambda: self.app.instrument.get("cf") == 48)
                    tuning_writes = device.writes[len(wire_before):]
                    self.assertIn(b"#cf0048.000\r", tuning_writes)
                    self.assertLess(tuning_writes.index(b"#tg\r"), tuning_writes.index(b"#cf0048.000\r"))
                    self.assertNotIn(b"#tg1\r", tuning_writes)
                    self.assertNotIn(b"#tg0\r", tuning_writes)
                    self.assertEqual(self.app.instrument.get("sp"), 200)
                else:
                    self.assertEqual(str(self.app.test_signal_button.cget("text")), "TEST SIGNAL ON")

                self.app.controls["tl"].variable.set(level)
                self.app.output_button.invoke()
                self.assertEqual(self.app.message[0], "set_output_level_first")
                self.assertNotIn(b"#tg1\r", device.writes)
                self.app.controls["tl"].apply_button.invoke()
                self.wait_until(lambda: self.app.instrument.get("tl") == float(level.replace(",", ".")))
                self.assertIn(payload, device.writes)
                self.app.output_button.invoke()
                self.wait_until(lambda: self.app.instrument.get("tg") == 1)
                if model == "HM5014-2":
                    self.app.test_signal_button.invoke()
                    self.assertTrue(self.app.test_tune_button.instate(("disabled",)))
                    self.app.dialog.destroy()
                else:
                    self.assertEqual(str(self.app.test_signal_button.cget("text")), "TEST SIGNAL OFF")
                self.app.output_button.invoke()
                self.wait_until(lambda: self.app.instrument.get("tg") == 0)
                self.app.connect_button.invoke()
                self.wait_until(lambda: self.app.analyzer is None)
                self.assertEqual(device.writes[-2:], [b"#kl0\r", b"#kl\r"])
                self.assertFalse(device.is_open)
            finally:
                self.stop_app()

    def test_transient_command_errors_do_not_pause_live_or_disable_markers(self):
        device = SimulatedPort("HM5014-2")
        with (
            patch("hameg_studio.app.list_ports.comports", return_value=[ListPortInfo("COM42")]),
            patch("hameg_studio.protocol.serial.Serial", return_value=device),
            patch.object(Preferences, "save"),
        ):
            self.start_app(device.model)
            app = self.app
            try:
                app.connect_button.invoke()
                self.wait_until(lambda: app.spectrum is not None)
                app.peak_button.invoke()
                previous = app.spectrum
                position = app.markers.positions[0]
                with patch.object(app.analyzer, "capture", side_effect=ProtocolTimeout("Transient failure")):
                    self.wait_until(lambda: app.message[0] == "state_retry")
                    self.assertIs(app.spectrum, previous)
                    app.marker_right_button.invoke()
                    self.assertEqual(app.markers.positions[0], position + 1)
                    self.assertTrue(app.live)

                with patch.object(app, "sync_view", wraps=app.sync_view) as sync_controls:
                    # The serial state check may already be queued. Let it finish,
                    # then observe one Live result before the next status check.
                    self.wait_until(lambda: app.current_job is not None and app.current_job[0] == "stream")
                    sync_controls.reset_mock()
                    self.wait_until(lambda: app.spectrum is not previous)
                    sync_controls.assert_not_called()
                self.assertEqual(app.markers.positions[0], position + 1)

                previous = app.spectrum
                with patch.object(app.analyzer, "set_value", side_effect=ProtocolTimeout("Missing reply")):
                    app.write_setting("cf", 600, "cf")
                    self.wait_until(lambda: app.message[0] == "transfer_error")
                self.assertTrue(app.live)
                self.wait_until(lambda: app.spectrum is not previous)
                self.assertEqual(app.markers.positions[0], position + 1)
            finally:
                self.stop_app()

    def test_hm5014_retunes_center_and_span_while_live_average_remains_selected(self):
        class ProtectedTuningPort(SimulatedPort):
            def reply_to(self, command):
                if command.startswith(("#cf", "#sp")) and len(command) > 3:
                    if self.settings["vm"] != "0" or self.settings["dm"] != "0":
                        return b""
                    reply = super().reply_to(command)
                    center = f"CF{float(self.settings['cf']):08.3f}".encode("ascii")
                    self.trace_reply = trace_frame(center=center)
                    return reply
                return super().reply_to(command)

        device = ProtectedTuningPort("HM5014-2")
        with (
            patch("hameg_studio.app.list_ports.comports", return_value=[ListPortInfo("COM42")]),
            patch("hameg_studio.protocol.serial.Serial", return_value=device),
            patch.object(Preferences, "save"),
        ):
            self.start_app(device.model)
            app = self.app
            try:
                app.connect_button.invoke()
                self.wait_until(lambda: app.spectrum is not None)
                app.average_button.invoke()
                self.wait_until(lambda: app.spectrum.mode == 3)
                app.peak_button.invoke()
                position = app.markers.positions[0]
                app.controls["cf"].variable.set("550.500")
                app.controls["cf"].apply_button.invoke()
                self.wait_until(lambda: app.spectrum.center_mhz == 550.5)
                app.run_command("#sp2", console=True)
                self.wait_until(lambda: app.spectrum.span_mhz == 2)
                self.assertEqual(app.spectrum.mode, 3)
                self.assertEqual(device.settings["dm"], "1")
                self.assertTrue(app.live)
                self.assertEqual(app.markers.positions[0], position)
                self.assertEqual(device.writes.count(b"#cf0550.500\r"), 1)
                self.assertEqual(device.writes.count(b"#sp2\r"), 1)

                device.ignored_queries.add("#dm1")
                app.controls["cf"].variable.set("600")
                app.controls["cf"].apply_button.invoke()
                self.wait_until(lambda: app.message[0] == "detection_restore_failed")
                self.assertEqual(app.message[1]["value"], 600)
                self.wait_until(lambda: app.spectrum.center_mhz == 600)
                self.assertFalse(app.average_active())
                self.assertTrue(app.live)
                self.assertEqual(device.writes.count(b"#cf0600.000\r"), 1)
            finally:
                self.stop_app()

    def test_hm5014_live_average_recovers_after_bad_frame_and_missing_lock_readback(self):
        device = SimulatedPort("HM5014-2")
        with (
            patch("hameg_studio.app.list_ports.comports", return_value=[ListPortInfo("COM42")]),
            patch("hameg_studio.protocol.serial.Serial", return_value=device),
            patch.object(Preferences, "save"),
        ):
            self.start_app(device.model)
            try:
                self.app.connect_button.invoke()
                self.wait_until(lambda: self.app.spectrum is not None)
                self.app.average_button.invoke()
                self.wait_until(lambda: self.app.spectrum.mode == 3)
                previous = self.app.spectrum
                device.trace_reply = bytes([255]) * 2112
                self.wait_until(lambda: self.app.message[0] == "trace_retry")
                self.assertIs(self.app.spectrum, previous)
                self.assertTrue(self.app.live)
                device.trace_reply = trace_frame(samples=bytes([150]) * 2001)
                self.wait_until(lambda: self.app.spectrum.samples[0] == 150)
                self.assertEqual(self.app.message[0], "trace_restored")
                device.ignored_queries.add("#kl")
                self.app.next_state = 0
                self.wait_until(lambda: self.app.message[0] == "state_retry")
                self.assertTrue(self.app.live)
                device.ignored_queries.clear()
                self.app.next_state = 0
                device.trace_reply = trace_frame(samples=bytes([149]) * 2001)
                self.wait_until(lambda: self.app.spectrum.samples[0] == 149)

                device.trace_reply = bytes([255]) * 2112
                self.wait_until(lambda: self.app.message[0] == "trace_retry")
                self.app.live_button.invoke()
                self.assertFalse(self.app.live)
                device.trace_reply = trace_frame()
                self.app.next_capture = 0
                self.app.capture_button.invoke()
                self.wait_until(lambda: self.app.spectrum.samples[0] == 0)
                self.assertFalse(self.app.live)
                self.app.connect_button.invoke()
                self.wait_until(lambda: self.app.analyzer is None)
                self.assertEqual(self.app.message, ("offline", {}, False))
                self.assertFalse(device.is_open)
            finally:
                self.stop_app()


if __name__ == "__main__":
    unittest.main()
