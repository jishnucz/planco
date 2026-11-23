"""Rough cost from the user's own rates: no assumed prices, rate x quantity, totals in the CSV."""
import pytest
from pydantic import ValidationError

from app.demo import demo_model
from app.model.schema import EstimateSettings
from app.quantities import compute_quantities, quantities_csv


def test_no_rate_no_price():
    q = compute_quantities(demo_model())
    assert all(i["rate"] is None and i["amount"] is None for i in q["items"])
    assert q["cost"]["total"] == 0 and q["cost"]["priced_items"] == 0


def test_amount_is_rate_times_quantity_and_only_priced_lines_add_up():
    m = demo_model()
    m.building.estimate.rates = {"paint-int": 28.0, "skirting": 95.5}
    q = compute_quantities(m)
    by = {i["id"]: i for i in q["items"]}
    assert by["paint-int"]["amount"] == round(28.0 * by["paint-int"]["quantity"], 2)
    assert by["skirting"]["amount"] == round(95.5 * by["skirting"]["quantity"], 2)
    assert q["cost"]["priced_items"] == 2
    assert q["cost"]["total"] == round(by["paint-int"]["amount"] + by["skirting"]["amount"], 2)
    csv = quantities_csv(q)
    assert "Rate (your own, INR per unit)" in csv and "Total of the 2 priced items" in csv and "Not a tender estimate" in csv


def test_rates_cannot_be_negative():
    with pytest.raises(ValidationError):
        EstimateSettings(rates={"paint-int": -5})
