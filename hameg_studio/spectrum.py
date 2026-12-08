from dataclasses import dataclass, field
from math import log10, sqrt


TOP_COUNT = 229
COUNTS_PER_DIVISION = 25
VERTICAL_DIVISIONS = 8
HORIZONTAL_DIVISIONS = 10
RF_INPUT_OHMS = 50
DISPLAY_UNITS = ("dBm", "mW", "mV RMS", "dBµV")


@dataclass
class TraceMarkers:
    """Positions on the displayed sweep, shared by the canvas and readout cards."""

    positions: list[int | None] = field(default_factory=lambda: [None, None])
    active: int = 0

    def bandwidth(self, spectrum: "Spectrum") -> float | None:
        low, high = self.positions
        if low is None or high is None or spectrum.frequency(low) is None:
            return None
        # A reversed pair stays negative so the operator can spot crossed edges.
        return spectrum.span_mhz * (high - low) / (len(spectrum.samples) - 1)


def frequency_text(mhz: float) -> str:
    # One sample can be less than 1 kHz at narrow spans. Keep at least the
    # usual three MHz decimal places, but preserve smaller sample steps.
    whole, decimals = f"{mhz:.7f}".split(".")
    return f"{whole}.{decimals.rstrip('0').ljust(3, '0')} MHz"


@dataclass(frozen=True)
class RFLevel:
    """Equivalent power and RMS voltage at the analyzer's terminated RF input."""

    milliwatts: float
    millivolts_rms: float
    db_microvolts: float

    @classmethod
    def from_dbm(cls, dbm: float) -> "RFLevel":
        milliwatts = 10 ** (dbm / 10)
        millivolts = sqrt(milliwatts * RF_INPUT_OHMS * 1000)
        return cls(milliwatts, millivolts, 20 * log10(millivolts * 1000))


def format_axis_level(dbm: float, unit: str) -> str:
    if unit == "dBm":
        return f"{dbm:g}"
    level = RFLevel.from_dbm(dbm)
    if unit == "mW":
        return f"{level.milliwatts:.3g}"
    if unit == "mV RMS":
        return f"{level.millivolts_rms:.3g}"
    if unit == "dBµV":
        return f"{level.db_microvolts:.1f}"
    raise ValueError(f"Unknown amplitude unit: {unit}")


@dataclass(frozen=True)
class Spectrum:
    samples: tuple[int, ...]
    center_mhz: float | None
    span_mhz: float | None
    reference_dbm: float | None
    scale_db: float | None
    mode: int | None = None
    uncalibrated: bool = False

    def frequency(self, index: int) -> float | None:
        if self.center_mhz is None or not self.span_mhz:
            return None
        return self.center_mhz + self.span_mhz * (index / (len(self.samples) - 1) - 0.5)

    def level(self, index: int) -> float | None:
        if self.reference_dbm is None or self.scale_db is None:
            return None
        return self.reference_dbm + self.scale_db * (self.samples[index] - TOP_COUNT) / COUNTS_PER_DIVISION


def spectrum_from_trace(trace, state: dict) -> Spectrum:
    mode = state.get("vm")
    # Memory B can have its own setup. A-B is a difference display. The wire
    # block does not include the reference and span metadata for those modes.
    absolute = mode in (0, 3, 4)
    return Spectrum(
        tuple(trace.samples),
        trace.center_mhz if trace.center_mhz is not None else state.get("cf"),
        state.get("sp") if absolute else None,
        state.get("rl") if absolute else None,
        state.get("db"),
        mode,
        state.get("uc") == 1,
    )
