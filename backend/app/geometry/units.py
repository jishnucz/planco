"""Unit conversion and formatting. Internal unit is the millimetre."""
from __future__ import annotations

import math
import re

MM_PER_INCH = 25.4
MM_PER_FOOT = 304.8
MM2_PER_M2 = 1_000_000.0
SQFT_PER_M2 = 10.763910416709722


def feet_inches_to_mm(feet: float, inches: float = 0.0) -> float:
    return feet * MM_PER_FOOT + inches * MM_PER_INCH


def mm_to_feet_inches(mm: float) -> tuple[int, float]:
    """Return (feet, inches) with inches in [0, 12)."""
    sign = -1 if mm < 0 else 1
    total_in = abs(mm) / MM_PER_INCH
    feet = int(total_in // 12)
    inches = total_in - feet * 12
    if inches >= 11.995:  # avoid 4'-12"
        feet += 1
        inches = 0.0
    return sign * feet, inches


def format_length(mm: float, units: str = "m", precision_in: float = 0.5) -> str:
    if units == "ft-in":
        feet, inches = mm_to_feet_inches(mm)
        inches = round(inches / precision_in) * precision_in
        if inches >= 12:
            feet += 1 if feet >= 0 else -1
            inches = 0
        inch_txt = f"{inches:g}"
        return f"{feet}'-{inch_txt}\""
    return f"{mm / 1000:.2f}"


def format_area(mm2: float, units: str = "m") -> str:
    m2 = mm2 / MM2_PER_M2
    if units == "ft-in":
        return f"{m2 * SQFT_PER_M2:.1f} sq ft"
    return f"{m2:.2f} m²"


_FT_IN = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*(?:'|ft|feet|foot)\s*-?\s*(?:(\d+(?:\.\d+)?)\s*(?:\"|in|inch|inches)?)?\s*$", re.I)
_IN = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*(?:\"|in|inch|inches)\s*$", re.I)
_METRIC = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*(mm|cm|m)?\s*$", re.I)


def parse_length(text: str, default_units: str = "m") -> float:
    """Parse "12'6\"", "12 ft 6 in", "3.6 m", "3600mm", "150 cm" into mm.

    A bare number is interpreted in ``default_units`` ("m" or "ft-in" -> feet).
    """
    t = text.strip()
    m = _FT_IN.match(t)
    if m:
        return feet_inches_to_mm(float(m.group(1)), float(m.group(2) or 0))
    m = _IN.match(t)
    if m:
        return float(m.group(1)) * MM_PER_INCH
    m = _METRIC.match(t)
    if m:
        value = float(m.group(1))
        unit = (m.group(2) or "").lower()
        if unit == "mm":
            return value
        if unit == "cm":
            return value * 10
        if unit == "m":
            return value * 1000
        return feet_inches_to_mm(value) if default_units == "ft-in" else value * 1000
    raise ValueError(f"Cannot parse length: {text!r}")


def round_to(value: float, module: float) -> float:
    if module <= 0:
        return value
    return round(value / module) * module


def floor_to(value: float, module: float) -> float:
    if module <= 0:
        return value
    return math.floor(value / module + 1e-9) * module
