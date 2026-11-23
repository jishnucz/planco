import pytest

from app.demo import demo_model
from app.jurisdictions import drawing_title, get_pack, list_packs, load_ruleset


def test_packs_load_and_reference_existing_rulesets():
    packs = list_packs()
    assert {"IN-KL", "IN-TN"} <= {p.code for p in packs}
    for p in packs:
        for lb in p.local_bodies:
            if lb.ruleset:
                rs = load_ruleset(lb.ruleset, p.code)
                assert rs["ruleset_id"] == lb.ruleset
                for rule in rs["rules"]:  # every rule records provenance and verification state
                    assert rule["source"]["document"] and "status" in rule["verification"] and rule["effective_date"]


def test_kerala_pack_contents():
    kl = get_pack("IN-KL")
    assert len(kl.districts) == 14
    assert {lb.id for lb in kl.local_bodies} == {"panchayat", "municipality", "corporation"}
    assert kl.submission["portal"] == "K-SMART" and kl.submission["verified"] is False


def test_title_composition_skips_missing_parts():
    m = demo_model()
    t = drawing_title(m)
    assert t.startswith("PLAN, ELEVATION, SECTION AND SITE PLAN SHOWING THE PROPOSED RESIDENTIAL BUILDING IN RE SY. No.")
    assert "GRAMA PANCHAYATH" in t and "THRISSUR DIST." in t
    m.plot.block_number = ""
    m.plot.taluk = ""
    t2 = drawing_title(m)
    assert "BLOCK" not in t2 and "TALUK" not in t2


@pytest.mark.parametrize("code", ["IN-KL", "IN-TN"])
def test_new_project_uses_pack_defaults(code):
    from app.main import new_model_for
    m = new_model_for(get_pack(code))
    assert m.plot.jurisdiction == code and m.project.display_units == "m"
