import pytest

from app.geometry.units import (
    MM_PER_FOOT, feet_inches_to_mm, format_area, format_length, mm_to_feet_inches, parse_length,
)


def test_feet_inches_round_trip():
    mm = feet_inches_to_mm(12, 6)
    assert mm == pytest.approx(3810.0)
    ft, inch = mm_to_feet_inches(mm)
    assert ft == 12 and inch == pytest.approx(6.0)


@pytest.mark.parametrize("text,expected", [
    ("12'6\"", 3810.0), ("12 ft 6 in", 3810.0), ("12ft", 3657.6), ("3.6 m", 3600.0), ("3600mm", 3600.0),
    ("150 cm", 1500.0), ("18\"", 457.2), ("12' - 0\"", 3657.6),
])
def test_parse_length(text, expected):
    assert parse_length(text) == pytest.approx(expected)


def test_parse_bare_number_uses_default_units():
    assert parse_length("12", "ft-in") == pytest.approx(12 * MM_PER_FOOT)
    assert parse_length("3.5", "m") == pytest.approx(3500)


def test_parse_rejects_garbage():
    with pytest.raises(ValueError):
        parse_length("twelve feet")


def test_formatting():
    assert format_length(3657.6, "ft-in") == "12'-0\""
    assert format_length(3810, "ft-in") == "12'-6\""
    assert format_length(3600, "m") == "3.60"
    assert format_length(feet_inches_to_mm(4, 11.9), "ft-in") == "5'-0\""  # rounds up, never 4'-12"
    assert format_area(10_000_000, "m") == "10.00 m²"
    assert format_area(10_000_000, "ft-in") == "107.6 sq ft"
