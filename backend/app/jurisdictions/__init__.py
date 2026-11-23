"""Jurisdiction packs: everything that differs between states lives in data.

Each pack is a folder under ``packs/`` containing ``pack.json`` (administrative
data, drawing conventions, submission notes, local body -> rule set mapping)
and ``rules/<ruleset>.json``. Adding a state means adding a folder; see
docs/ADDING_A_JURISDICTION.md.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

PACKS_DIR = Path(__file__).with_name("packs")


class LocalBody(BaseModel):
    id: str
    label: str
    title_suffix: str = ""
    ruleset: Optional[str] = None


class ParcelField(BaseModel):
    key: str
    label: str
    title_prefix: str = ""


class Pack(BaseModel):
    code: str
    name: str
    country: str = "IN"
    status: str = "draft"
    status_note: str = ""
    local_bodies: list[LocalBody]
    districts: list[str] = Field(default_factory=list)
    subdivision_label: str = "Taluk"
    parcel_fields: list[ParcelField] = Field(default_factory=list)
    defaults: dict = Field(default_factory=dict)
    drawing: dict = Field(default_factory=dict)
    submission: dict = Field(default_factory=dict)

    def local_body(self, lb_id: str) -> Optional[LocalBody]:
        return next((lb for lb in self.local_bodies if lb.id == lb_id), None)


@lru_cache(maxsize=None)
def _load_all() -> dict[str, tuple[Pack, Path]]:
    packs: dict[str, tuple[Pack, Path]] = {}
    for d in sorted(PACKS_DIR.iterdir()):
        f = d / "pack.json"
        if f.is_file():
            pack = Pack.model_validate(json.loads(f.read_text(encoding="utf-8")))
            packs[pack.code] = (pack, d)
    return packs


def list_packs() -> list[Pack]:
    return [p for p, _ in _load_all().values()]


def local_bodies(code: str) -> Optional[dict]:
    """The list of local bodies (panchayats, municipalities, corporations) by district, when the pack has one."""
    entry = _load_all().get(code)
    if not entry:
        return None
    f = entry[1] / "local_bodies.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def get_pack(code: str) -> Optional[Pack]:
    entry = _load_all().get(code)
    return entry[0] if entry else None


def load_ruleset(ruleset_id: str, code: str = "IN-KL") -> dict:
    entry = _load_all().get(code)
    if entry is None:
        raise KeyError(f"Unknown jurisdiction {code}")
    path = entry[1] / "rules" / f"{ruleset_id}.json"
    if not re.fullmatch(r"[A-Za-z0-9_-]+", ruleset_id) or not path.is_file():  # a name only: "..\\" would leave the folder on Windows
        raise KeyError(f"Rule set {ruleset_id} not found for {code}")
    return json.loads(path.read_text(encoding="utf-8"))


def resolve_ruleset(code: str, local_body_type: str) -> tuple[Optional[dict], Optional[str]]:
    """Rule set for a plot, or (None, reason) when it cannot be selected."""
    pack = get_pack(code)
    if pack is None:
        return None, f"Jurisdiction '{code}' is not supported."
    if local_body_type in ("", "unknown"):
        return None, f"Local body type is not specified ({', '.join(lb.label for lb in pack.local_bodies)}), so the applicable rule set cannot be selected."
    lb = pack.local_body(local_body_type)
    if lb is None:
        return None, f"'{local_body_type}' is not a local body type defined for {pack.name}."
    if not lb.ruleset:
        return None, f"No rule set is configured for {lb.label} in {pack.name}."
    return load_ruleset(lb.ruleset, code), None


def drawing_title(model) -> str:
    """Compose the sheet title from the pack template, skipping missing parts."""
    pack = get_pack(model.plot.jurisdiction) or get_pack("IN-KL")
    plot, proj = model.plot, model.project
    d = pack.drawing
    parcel = ", ".join(f"{pf.title_prefix} {str(getattr(plot, pf.key, '')).upper()}".strip()
                       for pf in pack.parcel_fields if getattr(plot, pf.key, ""))
    lb = pack.local_body(plot.local_body_type)
    values = {
        "proposal": (proj.proposal or "PROPOSED BUILDING").upper(),
        "parcel": parcel,
        "village": plot.village.upper(),
        "local_body_name": plot.local_body_name.upper(),
        "local_body_suffix": lb.title_suffix if lb else "",
        "taluk": plot.taluk.upper(),
        "district": plot.district.upper(),
    }
    parts = {}
    needs = {"parcel": ["parcel"], "village": ["village"], "local_body": ["local_body_name"], "taluk_district": ["taluk", "district"]}
    for key, tmpl in d.get("title_parts", {}).items():
        parts[key] = tmpl.format(**values) if all(values[n] for n in needs.get(key, [])) else ""
    return " ".join(d.get("title_template", "{proposal}").format(proposal=values["proposal"], **parts).split())
