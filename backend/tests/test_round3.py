"""Profile, paper sizes, site services, design gallery, AI key settings."""
import ezdxf
import pytest
from fastapi.testclient import TestClient

from app.demo import demo_model
from app.export.dxf_export import export_dxf
from app.export.pdf_export import export_pdf
from app.geometry.derive import derive_model
from app.geometry.services import place_services
from app.main import create_app
from app.rules.engine import evaluate_rules
from app.storage.db import Database


@pytest.fixture()
def client(tmp_path):
    return TestClient(create_app(Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}", tmp_path / "files")))


def _auth(c, email="r3@example.com"):
    t = c.post("/api/auth/register", json={"email": email, "password": "round3-pass-1", "name": "R"}).json()["token"]
    return {"Authorization": f"Bearer {t}"}


def test_services_are_placed_in_the_yard_and_checked():
    m, notes = place_services(demo_model(), ["well", "septic_tank", "soak_pit", "rainwater_pit"])
    # the demo plot has 1-2.8 m yards: a well 1.2 m from the boundary (KPBR Rule 75(2)) and 7.5 m from the septic tank does not fit,
    # so it is left out with a reason instead of being squeezed in front of the entrance
    assert {s.kind for s in m.plot.services} == {"septic_tank", "soak_pit", "rainwater_pit"}
    assert any("well" in n for n in notes)
    d = derive_model(m)
    outer = d["floors"][0]["_shapes"]["outer"]
    from app.geometry.services import shape
    assert all(not shape(s).intersects(outer) for s in m.plot.services)  # nothing inside the house
    rules = evaluate_rules(m, d)["results"]
    r = next(x for x in rules if x["rule_id"].endswith("SEPTIC-BOUNDARY"))
    assert r["status"] == "requires_review" and r["indicative"] == "pass"  # source-checked rule: never claims compliance


@pytest.mark.parametrize("paper,size", [("A4", (297, 210)), ("A3", (420, 297)), ("A1", (841, 594))])
def test_paper_sizes(tmp_path, paper, size):
    import pypdfium2
    info = export_pdf(demo_model(), tmp_path / "s.pdf", paper, auto_paper=False)
    assert info["sheet"] == paper
    w, h = pypdfium2.PdfDocument(str(tmp_path / "s.pdf"))[0].get_size()
    assert (round(w / 72 * 25.4), round(h / 72 * 25.4)) == size
    export_dxf(demo_model(), tmp_path / "s.dxf", paper=paper)
    assert f"{paper} PERMIT SHEET" in [lay.name for lay in ezdxf.readfile(tmp_path / "s.dxf").layouts]


def test_profile_password_and_engineer_on_sheet(client):
    h = _auth(client)
    r = client.put("/api/profile", json={"name": "Er. Test", "phone": "9000000000", "role": "engineer", "licence_no": "LIC-123"}, headers=h)
    assert r.status_code == 200 and r.json()["licence_no"] == "LIC-123"
    assert client.get("/api/profile", headers=h).json()["role"] == "engineer"
    p = client.post("/api/projects", json={"demo": True}, headers=h).json()
    art = client.post(f"/api/projects/{p['id']}/exports", json={"kind": "pdf", "paper": "A4"}, headers=h).json()
    assert art["filename"].endswith("_A4.pdf") and art["meta"]["sheet"] == "A4"
    assert client.post("/api/auth/password", json={"current": "wrong-pass", "new": "new-pass-123"}, headers=h).status_code == 403
    assert client.post("/api/auth/password", json={"current": "round3-pass-1", "new": "new-pass-123"}, headers=h).status_code == 200
    assert client.post("/api/auth/login", json={"email": "r3@example.com", "password": "new-pass-123"}).status_code == 200


def test_services_endpoint(client):
    h = _auth(client)
    p = client.post("/api/projects", json={"demo": True}, headers=h).json()
    r = client.post(f"/api/projects/{p['id']}/services", json={"kinds": ["well", "septic_tank", "soak_pit"], "base_revision": p["revision"]}, headers=h)
    assert r.status_code == 200
    items = r.json()["analysis"]["derived"]["site"]["services"]["items"]
    assert sorted(i["kind"] for i in items) == ["septic_tank", "soak_pit"]  # no lawful room for the well on this plot
    assert any("well" in n for n in r.json()["notes"])
    r = client.post(f"/api/projects/{p['id']}/services", json={"kinds": [], "base_revision": r.json()["revision"]}, headers=h)
    assert r.json()["analysis"]["derived"]["site"]["services"]["items"] == []


def test_gallery_and_start_from_design(client):
    g = client.get("/api/designs").json()  # public
    from app.designs import HIDDEN, TEMPLATES
    assert len(g) == len(TEMPLATES) - len(HIDDEN) and all(d["derived"]["floors"] for d in g)
    h = _auth(client)
    two = next(d for d in g if d["floors"] == 2)
    p = client.post("/api/projects", json={"design": two["id"]}, headers=h).json()
    assert len(p["model"]["building"]["floors"]) == 2 and p["name"] == two["title"]


def test_ai_settings_write_env(client, tmp_path, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "BASE_DIR", tmp_path)
    for k in ("GEMINI_API_KEY", "GROQ_API_KEY", "NVIDIA_API_KEY", "ANTHROPIC_API_KEY", "KBP_AI_PROVIDER"):
        monkeypatch.delenv(k, raising=False)
    h = _auth(client)
    assert client.get("/api/settings/ai", headers=h).json()["editable"] is True
    r = client.put("/api/settings/ai", json={"provider": "groq", "api_key": "gsk-test-123"}, headers=h).json()
    assert r["provider"] == "groq" and r["keys"]["groq"] is True and "gsk-test-123" not in str(r)
    assert "GROQ_API_KEY=gsk-test-123" in (tmp_path / ".env").read_text()
    r = client.put("/api/settings/ai", json={"provider": "groq", "api_key": ""}, headers=h).json()
    assert r["keys"]["groq"] is False and "GROQ_API_KEY" not in (tmp_path / ".env").read_text()


@pytest.mark.parametrize("text,length,width", [
    ("make the master bedroom 14 feet 3 inches by 10 feet", 4343.4, 3048.0),
    ("make the kitchen 10'6\" by 12'", 3657.6, 3200.4),
    ("make bedroom 1 12 ft 6 in by 10 ft", 3810.0, 3048.0),
])
def test_feet_and_inches_are_understood(text, length, width):
    from app.ai.offline import parse_instruction
    op = parse_instruction(text).operations[0]
    assert op.length_mm == pytest.approx(length, abs=0.5) and op.breadth_mm == pytest.approx(width, abs=0.5)


def test_published_kerala_room_sizes_are_drawn_exactly():
    """Room sizes from a published Kerala plan, given in the design request, come out as published (clear sizes)."""
    from app.ai.assistant import run_assistant
    from app.ai.providers import OfflineProvider
    from app.model.schema import BuildingModel
    m = BuildingModel()
    m.project.display_units = "ft-in"
    out = run_assistant(m, "build a 1 bedroom house with 1 attached toilet and 1 common toilet with master bedroom 14 feet 3 inches by 10 feet, "
                           "living 16 feet by 10 feet, dining 10 feet 6 inches by 16 feet, kitchen 10 feet by 16 feet, "
                           "plot 50 by 55 feet, road on the east 5 m wide", [], OfflineProvider())
    m = BuildingModel.model_validate(out["alternatives"][0]["model"])
    rooms = {r["name"]: r for r in derive_model(m)["floors"][0]["rooms"]}
    assert rooms["Master Bedroom"]["label"] == "14'-3\" x 10'-0\""
    assert rooms["Dining"]["label"] == "16'-0\" x 10'-6\""
    assert rooms["Living"]["label"] == rooms["Kitchen"]["label"] == "16'-0\" x 10'-0\""


def test_ksmart_route_and_application_values():
    from app.export.package import _details, submission_route
    m = demo_model()
    d = derive_model(m)
    r = submission_route(m, d)
    assert r["key"] == "panchayat_low_risk" and r["form"] == "Appendix A1A" and "p.66" in r["source"]
    assert "Land documents: deed, land tax receipt, possession certificate" in r["checklist"]
    m.plot.local_body_type = "municipality"
    r = submission_route(m, d)
    # since 29.10.2025 a low-risk house in a municipality also gets the self-certified route (KMBR rule 4(2), S.R.O. 1240/2025)
    assert r["key"] == "municipality_low_risk" and "S.R.O. No.1240/2025" in r["source"] and any("Key map" in c for c in r["checklist"])
    assert submission_route(m, {**d, "totals": {**d["totals"], "builtup": 300e6}})["key"] == "municipality"
    m.plot.local_body_type = "panchayat"
    d["totals"]["builtup"] = 300e6  # 300 sq m: not less than the low-risk limit
    assert submission_route(m, d)["key"] == "panchayat"
    text = _details(demo_model(), d)
    assert "4. Details of plot" in text and "(vi) Extent: 222.97" in text and "18-19. Certificates by the empanelled licensee" in text


def test_ifc_download_and_in_package(client):
    import io
    import zipfile
    h = _auth(client, "ifc@example.com")
    p = client.post("/api/projects", json={"demo": True}, headers=h).json()
    art = client.post(f"/api/projects/{p['id']}/exports", json={"kind": "ifc"}, headers=h).json()
    assert art["filename"].endswith(".ifc") and art["meta"]["schema"] == "IFC4" and art["meta"]["counts"]["IfcSpace"] > 0
    data = client.get(f"/api/artifacts/{art['id']}/download", headers=h).content
    assert data.startswith(b"ISO-10303-21")
    pkg = client.post(f"/api/projects/{p['id']}/exports", json={"kind": "package"}, headers=h).json()
    names = zipfile.ZipFile(io.BytesIO(client.get(f"/api/artifacts/{pkg['id']}/download", headers=h).content)).namelist()
    assert any(n.endswith(".ifc") for n in names)


def test_prayer_room_always_has_a_door():
    """Seed 11 used to put the pooja room between the sit-out and a toilet with no door at all."""
    from app.designs import TEMPLATES, _brief
    from app.geometry.derive import derive_model
    from app.geometry.generator import generate_layouts
    from app.geometry.validate import validate_model
    t = next(x for x in TEMPLATES if x[0] == "kerala-traditional-3bhk")
    m = generate_layouts(_brief(t), count=1, seed=11).models[0]
    codes = [e["code"] for e in validate_model(m, derive_model(m)) if e["severity"] == "error"]
    assert "room_unreachable" not in codes


def test_first_design_alone_for_the_guest_page(client):
    one = client.get("/api/designs?limit=1").json()
    assert len(one) == 1 and one[0]["derived"]["floors"] and "model" not in one[0]
