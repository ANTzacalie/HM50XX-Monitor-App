import tkinter as tk
from tkinter import font

from .preferences import TRACE_FOCUS_LEVELS, TRACE_INTENSITY_LEVELS
from .spectrum import (
    COUNTS_PER_DIVISION, HORIZONTAL_DIVISIONS, TOP_COUNT, VERTICAL_DIVISIONS, Spectrum,
    format_axis_level,
)


TRACE_WIDTHS = {"normal": 1.4, "sharp": 1.0, "soft": 2.8}
TRACE_PALETTE = {
    "red": ("#ff7479", "#b42335"), "yellow": ("#f6d154", "#846000"),
    "white": ("#ffffff", "#ffffff"), "blue": ("#74afff", "#205cb3"),
    "brown": ("#c28b61", "#774423"),
}
MARKER_COLORS = ("marker", "marker_red")


def blend_trace_color(color: str, background: str, intensity: int) -> str:
    """Interpolate a trace palette color toward the plot background."""
    weight = intensity / 100
    foreground_channels = bytes.fromhex(color[1:])
    background_channels = bytes.fromhex(background[1:])
    channels = bytes(
        round(base + (ink - base) * weight)
        for ink, base in zip(foreground_channels, background_channels, strict=True)
    )
    return "#" + channels.hex()


class SpectrumDisplay(tk.Canvas):
    """Draw the instrument's ten-by-eight graticule from a sweep snapshot."""

    def __init__(self, parent, colors, translate, markers, marker_callback):
        super().__init__(parent, background=colors["screen"], highlightthickness=0,
                         borderwidth=0, cursor="crosshair", takefocus=True)
        self.colors = colors
        self.translate = translate
        self.marker_callback = marker_callback
        self.spectrum: Spectrum | None = None
        self.markers = markers
        self.stroke = colors["trace"]
        self.fill = colors["trace_fill"]
        self.outline_white = False
        self.bounds = None
        self._grid_key = None
        self._trace_key = None
        self._trace_points: list[float] = []
        self.empty_hint = "trace_hint"
        self.trace_focus = "normal"
        self.trace_intensity = 100
        self.axis_unit = "dBm"
        self.mono = font.Font(root=parent, family="Consolas", size=10)
        self.bind("<Configure>", lambda _event: self.draw())
        self.bind("<Button-1>", self.place_marker)
        self.bind("<Left>", lambda _event: self.move_marker(-1))
        self.bind("<Right>", lambda _event: self.move_marker(1))
        self.bind("<Escape>", lambda _event: self.select_marker(None))

    def show(self, spectrum, empty_hint="trace_hint"):
        self.spectrum = spectrum
        if spectrum:
            for number, position in enumerate(self.markers.positions):
                if position is not None and not 0 <= position < len(spectrum.samples):
                    self.markers.positions[number] = None
        self.empty_hint = empty_hint
        self.draw()

    def set_appearance(self, focus: str, intensity: int) -> None:
        """Adjust the local trace stroke and contrast."""
        if focus not in TRACE_FOCUS_LEVELS or intensity not in TRACE_INTENSITY_LEVELS:
            raise ValueError("Invalid trace focus or intensity.")
        if (focus, intensity) != (self.trace_focus, self.trace_intensity):
            self.trace_focus = focus
            self.trace_intensity = intensity
            self.draw()

    def peak(self):
        if self.spectrum is not None:
            samples = self.spectrum.samples
            self.select_marker(max(range(len(samples)), key=samples.__getitem__))

    def select_marker(self, index):
        self.markers.positions[self.markers.active] = index
        self.draw_markers()
        self.marker_callback()

    def move_marker(self, offset):
        if self.spectrum is not None:
            index = self.markers.positions[self.markers.active]
            if index is not None:
                self.select_marker(max(0, min(len(self.spectrum.samples) - 1, index + offset)))

    def place_marker(self, event):
        if self.bounds is None or self.spectrum is None:
            return
        left, top, right, bottom = self.bounds
        if left <= event.x <= right and top <= event.y <= bottom:
            self.focus_set()
            fraction = (event.x - left) / (right - left)
            self.select_marker(round(fraction * (len(self.spectrum.samples) - 1)))

    def draw(self):
        left, top = max(65, self.mono.measure("-0.000123") + 12), 25
        right, bottom = self.winfo_width() - 24, self.winfo_height() - 58
        spectrum = self.spectrum
        bounds = (left, top, right, bottom) if right > left and bottom > top else None
        if bounds is None:
            if self.bounds is not None:
                self.delete("all")
                self._grid_key = self._trace_key = None
                self._trace_points.clear()
            self.bounds = None
            return
        self.bounds = bounds
        scale = None if spectrum is None else (
            spectrum.center_mhz, spectrum.span_mhz, spectrum.reference_dbm, spectrum.scale_db,
            spectrum.mode, spectrum.uncalibrated, len(spectrum.samples),
        )
        grid_key = (bounds, scale, self.axis_unit, self.empty_hint)
        if grid_key != self._grid_key:
            self.delete("all")
            self._draw_grid()
            self._grid_key = grid_key
            self._trace_key = None
        if spectrum is not None:
            trace_key = (spectrum.samples, self.trace_focus, self.trace_intensity,
                         self.stroke, self.fill, self.outline_white)
            if trace_key != self._trace_key:
                self._draw_trace(spectrum)
                self._trace_key = trace_key
        else:
            self._trace_points.clear()
        self.draw_markers()

    def _draw_grid(self):
        left, top, right, bottom = self.bounds
        width, height = right - left, bottom - top
        colors = self.colors
        spectrum = self.spectrum
        for division in range(HORIZONTAL_DIVISIONS + 1):
            x = left + width * division / HORIZONTAL_DIVISIONS
            self.create_line(x, top, x, bottom, fill=colors["cross" if division == 5 else "grid"])
        for division in range(VERTICAL_DIVISIONS + 1):
            y = top + height * division / VERTICAL_DIVISIONS
            self.create_line(left, y, right, y, fill=colors["cross" if division == 4 else "grid"])
            if spectrum and spectrum.scale_db:
                amplitude = -division * spectrum.scale_db
                if spectrum.reference_dbm is not None:
                    label = format_axis_level(amplitude + spectrum.reference_dbm, self.axis_unit)
                else:
                    label = f"{amplitude:g}"
            else:
                label = f"{-division:g}"
            self.create_text(left - 9, y, text=label, fill=colors["readout"],
                             anchor="e", font=self.mono)

        for tick in range(1, 50):
            x = left + width * tick / 50
            size = 4 if tick % 5 == 0 else 2
            middle = (top + bottom) / 2
            self.create_line(x, middle - size, x, middle + size, fill=colors["cross"])
        for tick in range(1, 40):
            y = top + height * tick / 40
            size = 4 if tick % 5 == 0 else 2
            middle = (left + right) / 2
            self.create_line(middle - size, y, middle + size, y, fill=colors["cross"])

        show_frequency = spectrum is not None and spectrum.frequency(0) is not None
        for division in range(0, 11, 2):
            x = left + width * division / 10
            if show_frequency:
                frequency = spectrum.frequency(round((len(spectrum.samples) - 1) * division / 10))
                text = f"{frequency:.3f}".rstrip("0").rstrip(".")
            else:
                text = f"{division * 10}"
            self.create_text(x, bottom + 12, anchor="n", text=text,
                             fill=colors["readout"], font=self.mono)
        x_label = "frequency" if show_frequency else "sweep_position"
        if spectrum is not None and spectrum.span_mhz == 0:
            x_label = "time_position"
        self.create_text((left + right) / 2, bottom + 36, text=self.translate(x_label),
                         font=("Segoe UI", 9), fill=colors["readout"])
        y_label = self.axis_unit if spectrum and spectrum.reference_dbm is not None else self.translate("graticule_db")
        if not spectrum or not spectrum.scale_db:
            y_label = "DIV"
        self.create_text(left + 4, top - 11, text=y_label, anchor="w",
                         font=self.mono, fill=colors["readout"])

        if spectrum is not None:
            readout = self.translate("unknown_trace_mode" if spectrum.mode is None else f"mode_{spectrum.mode}")
            if spectrum.uncalibrated:
                readout += f"  ·  {self.translate('uncalibrated')}"
            self.create_text(right, top - 11, text=readout, anchor="e",
                             font=self.mono, fill=colors["warning" if spectrum.uncalibrated else "readout"])
        else:
            x, y = (left + right) / 2, (top + bottom) / 2
            self.create_text(x, y - 13, text=self.translate("trace_empty"),
                             font=("Segoe UI Semibold", 17), fill=colors["trace"])
            self.create_text(x, y + 20, text=self.translate(self.empty_hint),
                             font=("Segoe UI", 10), fill=colors["readout"],
                             width=max(200, width - 30))

    def _draw_trace(self, spectrum):
        left, top, right, bottom = self.bounds
        width, height = right - left, bottom - top
        colors = self.colors
        points = []
        top_fraction = COUNTS_PER_DIVISION * VERTICAL_DIVISIONS
        for index, sample in enumerate(spectrum.samples):
            x = left + width * index / (len(spectrum.samples) - 1)
            fraction = min(1, max(0, (TOP_COUNT - sample) / top_fraction))
            points.extend((x, top + height * fraction))
        self._trace_points = points
        self.delete("signal")
        trace_fill = blend_trace_color(self.fill, colors["screen"], self.trace_intensity)
        area = self.create_polygon(left, bottom, *points, right, bottom,
                                   fill=trace_fill, tags="signal")
        self.tag_lower(area)
        trace_color = blend_trace_color(self.stroke, colors["screen"], self.trace_intensity)
        stroke_width = TRACE_WIDTHS[self.trace_focus]
        if self.outline_white:
            self.create_line(*points, fill=colors["readout"], width=stroke_width + 2, tags="signal")
        self.create_line(*points, fill=trace_color, width=stroke_width, tags=("signal", "trace"))

    def draw_markers(self):
        self.delete("markers")
        if not self._trace_points:
            return
        _, top, _, bottom = self.bounds
        for number in (1 - self.markers.active, self.markers.active):
            index = self.markers.positions[number]
            if index is None:
                continue
            x, y = self._trace_points[2 * index:2 * index + 2]
            ink = self.colors[MARKER_COLORS[number]]
            self.create_line(x, top, x, bottom, fill=ink, dash=(4, 5), tags="markers")
            # Different shapes keep both cursors identifiable when they coincide.
            if number == 0:
                self.create_polygon(x, y - 8, x + 8, y, x, y + 8, x - 8, y,
                                    fill="", outline=ink, width=2, tags="markers")
            else:
                self.create_rectangle(x - 4, y - 4, x + 4, y + 4,
                                      outline=ink, width=2, tags="markers")
