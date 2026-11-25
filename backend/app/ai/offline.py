"""Deterministic natural-language parser used when no LLM is configured.

It understands a fixed set of drafting instructions, tells the user exactly how
it interpreted them, asks when something essential is missing, and says so
plainly when it does not understand a request instead of guessing.
"""
from __future__ import annotations

import re
from typing import Optional

from app.ai.plan import RoomSize, AIPlan, FlatOp, GenerateRequest, RequirementUpdates, SiteUpdates
from app.geometry.units import MM_PER_FOOT, parse_length

NUM = r"(\d+(?:\.\d+)?)"
UNIT = r"\s*(ft|feet|foot|'|m|metres?|meters?|mm|cm)?"
WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "a": 1, "an": 1, "single": 1, "double": 2}
ROOM = r"(?:the\s+)?([a-z][a-z0-9 \-()]*?)"
DIRS = {"north": "N", "northern": "N", "south": "S", "southern": "S", "east": "E", "eastern": "E", "west": "W", "western": "W"}
DIR = r"(north|northern|south|southern|east|eastern|west|western)"

HELP = ("The offline assistant understands, for example: 'create a 2-bedroom house', 'create three alternative floor plans', "
        "'change the living room to 15 by 12 feet', 'increase the living room length to 15 feet', "
        "'make bedroom two 10 feet wide and 12 feet long', 'move the kitchen next to the dining room', "
        "'move the main entrance to the north wall', 'add a road along the eastern boundary, 12 feet wide', "
        "'change the road width to 12 feet', 'change the plot length from 50 feet to 60 feet', "
        "'move the building 3 feet away from the southern boundary', 'add a staircase beside the living room', "
        "'undo the last change', 'restore the previous version'. Configure an LLM provider for free-form requests.")


def _num(tok: str) -> Optional[int]:
    tok = tok.lower()
    if tok.isdigit():
        return int(tok)
    return WORDS.get(tok)


def _length(value: str, unit: Optional[str], default_units: str) -> float:
    unit = (unit or "").lower().strip()
    if unit in ("ft", "feet", "foot", "'"):
        return float(value) * MM_PER_FOOT
    if unit in ("m", "metre", "metres", "meter", "meters"):
        return float(value) * 1000
    if unit == "mm":
        return float(value)
    if unit == "cm":
        return float(value) * 10
    return parse_length(value, default_units)


def _unit_name(u: Optional[str], default_units: str) -> str:
    return u or ("ft" if default_units == "ft-in" else "m")


# A small Malayalam vocabulary so common requests work without an LLM. Full Malayalam
# understanding needs the Claude provider.
MALAYALAM = [
    ("കിടപ്പുമുറികൾ", " bedrooms "), ("കിടപ്പുമുറി", " bedroom "), ("ബെഡ്റൂം", " bedroom "), ("ബെഡ്‌റൂം", " bedroom "),
    ("കുളിമുറി", " toilet "), ("ശുചിമുറി", " toilet "), ("ടോയ്‌ലറ്റ്", " toilet "), ("ടോയ്ലറ്റ്", " toilet "), ("ബാത്ത്റൂം", " bathroom "),
    ("അടുക്കള", " kitchen "), ("സ്വീകരണമുറി", " living room "), ("ഹാൾ", " living room "), ("ഊണുമുറി", " dining room "),
    ("കോണിപ്പടി", " staircase "), ("സ്റ്റെയർ", " staircase "), ("കാർ പോർച്ച്", " car porch "), ("പോർച്ച്", " car porch "),
    ("വീട്", " house "), ("പ്ലോട്ട്", " plot "), ("സ്ഥലം", " plot "), ("റോഡിന്റെ", " road "), ("റോഡ്", " road "), ("വഴി", " road "),
    ("ആക്കുക", " "), ("ആക്കൂ", " "),
    ("അടി", " feet "), ("മീറ്റർ", " m "), ("നീളം", " length "), ("വീതി", " width "), ("ബൈ", " by "),
    ("വടക്ക്", " north "), ("തെക്ക്", " south "), ("കിഴക്ക്", " east "), ("പടിഞ്ഞാറ്", " west "),
    ("ഒന്ന്", " 1 "), ("ഒരു", " 1 "), ("രണ്ട്", " 2 "), ("രണ്ടു", " 2 "), ("മൂന്ന്", " 3 "), ("നാല്", " 4 "), ("അഞ്ച്", " 5 "),
    ("ഉണ്ടാക്കുക", " create "), ("ഉണ്ടാക്കൂ", " create "), ("നിർമ്മിക്കുക", " create "), ("വേണം", " want "), ("പണിയുക", " build "),
    ("പഴയപടി", " undo "), ("വലുതാക്കുക", " increase "),
]


def normalise(text: str) -> str:
    t = text
    for ml, en in MALAYALAM:
        t = t.replace(ml, en)
    return t


def parse_instruction(text: str, default_units: str = "ft-in") -> AIPlan:
    t = " ".join(normalise(text).lower().strip().rstrip(".").split())
    # feet and inches as one figure: 14 feet 3 inches, 14 ft 3 in, 14'3", 14' 3'' -> 14.25 feet
    t = re.sub(r"(\d+(?:\.\d+)?)\s*(?:feet|foot|ft|')\s*(?:and\s+)?(\d+(?:\.\d+)?)\s*(?:inches|inch|in\b|\"|'')",
               lambda mm: f"{float(mm.group(1)) + float(mm.group(2)) / 12:.4f} feet", t)
    ops: list[FlatOp] = []
    req = RequirementUpdates()
    gen: Optional[GenerateRequest] = None
    notes: list[str] = []
    unsupported: list[str] = []
    questions: list[str] = []
    history = None
    L = lambda v, u: round(_length(v, u, default_units), 1)  # noqa: E731

    # ---- history
    if re.search(r"\bundo\b", t):
        history = "undo"
        notes.append("undo the last change")
    elif re.search(r"\bredo\b", t):
        history = "redo"
        notes.append("redo the last undone change")
    elif re.search(r"\b(restore|go back to|revert to)\s+(the\s+)?(previous|last|earlier)\s+(saved\s+)?version", t):
        history = "restore_previous_version"
        notes.append("restore the most recent saved version that differs from the current drawing")

    # ---- whole-layout requirements
    m = re.search(r"\b(\d+|one|two|three|four|five|six|single|double)[\s-]*(?:bed ?rooms?|bhk|beds?)\b", t)
    if m and _num(m.group(1)) and re.search(r"\b(create|design|make|generate|plan|draw|want|need|house|home|build|construct|with|bhk)\b", t) \
            and not re.search(r"bedroom\s+(\d|one|two|three|four)\b(?![\s-]*(?:storey|story|floor|attached|toilet|bath))", t):
        req.bedrooms = _num(m.group(1))
        notes.append(f"{req.bedrooms} bedroom(s)")
        gen = GenerateRequest(count=3)
    if gen is not None:  # "3 bedroom house with a pooja room and a study"
        extra = [k for k, pat in (("prayer", r"\b(?:pooja|puja|prayer)\s*room\b"), ("study", r"\bstudy(?:\s*room)?\b"),
                                  ("store", r"\bstore\s*room\b")) if re.search(pat, t)]
        if extra:
            req.extra_rooms = extra
            notes.append("with " + ", ".join({"prayer": "a prayer room", "study": "a study", "store": "a store room"}[k] for k in extra))
    m = re.search(r"\b(\d+|one|two|three|four|five|six)\s+(attached\s+)?(?:bath ?rooms?|toilets?|baths?|washrooms?)\b", t)
    if m and _num(m.group(1)) is not None:
        total = _num(m.group(1))
        if m.group(2):
            req.attached_baths = total
            notes.append(f"{total} attached toilet(s)")
        else:
            beds = req.bedrooms
            attached = min(beds, max(total - 1, 0)) if beds else max(total - 1, 0)
            req.attached_baths, req.common_baths = attached, total - attached
            notes.append(f"{total} toilet(s): {attached} attached to bedrooms, {total - attached} common (change if you want it differently)")
        if gen is None and re.search(r"\b(create|design|make|build|house|home|with)\b", t):
            gen = GenerateRequest(count=3)
    m = re.search(r"\b(\d+|one|two|three|four|five)\s+(?:alternative|option|layout|variant|different)s?(?:\s+(?:floor\s+)?(?:plans?|layouts?|options?))?", t)
    if m and _num(m.group(1)) and re.search(r"altern|option|layout|plan|variant", t):
        gen = GenerateRequest(count=min(_num(m.group(1)), 5))
    elif re.search(r"\b(alternatives?|other layouts?|regenerate|generate (?:new )?(?:layouts?|plans?|options?))\b", t) and gen is None:
        gen = GenerateRequest(count=3)
    m = re.search(r"\b(\d+|one|two|three|four)[\s-]*(?:storey|story|floor)s?\b", t)
    if m and _num(m.group(1)) and not re.search(r"floor plans?", t):
        req.floors = _num(m.group(1))
        if req.floors > 1:
            req.staircase = True
    if re.search(r"(stair(?:case)?s?)\s+(?:near|close to|next to|by)\s+(?:the\s+)?(entrance|entry|main door|front)", t):
        req.staircase_near_entrance = True
        req.staircase = True
        gen = gen or GenerateRequest(count=3)
        notes.append("staircase near the entrance")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:sq\.?\s*ft|sqft|square feet)", t)
    if m:
        req.target_builtup_m2 = float(m.group(1)) / 10.7639
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:sq\.?\s*m|sqm|m2|square met)", t)
    if m:
        req.target_builtup_m2 = float(m.group(1))

    # ---- site description for a new project
    site = SiteUpdates()
    m = re.search(r"\b(?:plot|land|site|property)\b(?: is| of| size| measures?)?[^0-9]{0,12}" + NUM + UNIT + r"\s*(?:by|x|×|\*)\s*" + NUM + UNIT, t) \
        or re.search(NUM + UNIT + r"\s*(?:by|x|×|\*)\s*" + NUM + UNIT + r"\s*(?:plot|land|site|property)\b", t)  # "a 30 by 50 feet plot"
    if m and not re.search(r"\bplot (length|width|depth)\b", t):
        u2 = m.group(4) or m.group(2)
        site.plot_width_mm = L(m.group(1), m.group(2) or u2)
        site.plot_depth_mm = L(m.group(3), u2)
        notes.append(f"plot {m.group(1)} x {m.group(3)} {_unit_name(u2, default_units)} (width along the road x depth)")
    road_handled = False
    m = re.search(r"road\s+(?:is\s+)?(?:on\s+|to\s+|at\s+)?(?:the\s+)?" + DIR, t) or re.search(r"\b" + DIR + r"[\s-]*(?:facing|side)?\s+road\b(?! width)", t)
    if m and not re.search(r"\badd\b.*\broad\b", t):
        site.road_side = DIRS[m.group(1)]
    m = re.search(NUM + r"\s*(m|metres?|meters?|ft|feet)\s*(?:wide\s+)?road", t) \
        or re.search(r"road\s+(?:is\s+)?(?:on\s+|to\s+|at\s+)?(?:the\s+)?" + DIR + r"(?:\s+side)?[\s,]*(?:which is\s+|of\s+|and\s+)?" + NUM
                     + r"\s*(m|metres?|meters?|ft|feet)\b(?!\s*(?:by|x)\b)", t)  # "road on the south 5 m wide"
    if m and not re.search(r"\badd\b.*\broad\b|road width", t):
        v, unit = float(m.group(m.re.groups - 1)), m.group(m.re.groups)  # width and unit are the last two groups
        site.road_width_m = round(v * 0.3048, 2) if unit.startswith("f") else v
    for side in ("front", "rear", "left", "right"):
        m = re.search(side + r"\s+(?:setback|yard|open space)\s*(?:of|is|=)?\s*" + NUM + UNIT, t)
        if m:
            setattr(site, f"{side}_setback_mm", L(m.group(1), m.group(2)))
    for lb in ("panchayat", "municipality", "corporation"):
        if re.search(r"\b" + lb, t):
            site.local_body_type = lb
    for district in ("thiruvananthapuram", "kollam", "pathanamthitta", "alappuzha", "kottayam", "idukki", "ernakulam",
                     "thrissur", "palakkad", "malappuram", "kozhikode", "wayanad", "kannur", "kasaragod"):
        if re.search(r"\b" + district + r"\b", t):
            site.district = district.title()
    if any(v is not None for k, v in site.model_dump().items() if not k.startswith("plot_")):
        notes.append("site details: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in site.model_dump(exclude_none=True).items()
                                                  if not k.startswith("plot_")))

    # ---- roads
    m = re.search(r"\badd\s+(?:a\s+|an\s+)?(?:new\s+)?(?:(\d+(?:\.\d+)?)" + UNIT + r"\s*(?:wide\s+)?)?road\s+(?:along|on|to|at)\s+(?:the\s+)?" + DIR, t)
    if m:
        road_handled = True
        side = DIRS[m.group(3)]
        width = L(m.group(1), m.group(2)) if m.group(1) else None
        w2 = re.search(r"(?:width|wide)\D{0,15}" + NUM + UNIT, t[m.end():]) or re.search(NUM + UNIT + r"\s*wide", t[m.end():])
        if width is None and w2:
            width = L(w2.group(1), w2.group(2))
        ops.append(FlatOp(op="add_road", side=side, road_width_mm=width))
        if width is None:
            questions.append(f"What is the width of the road along the {side} boundary?")
        else:
            notes.append(f"road along the {side} boundary, {width / 1000:.2f} m wide (as you entered it; not a verified survey)")
    m = re.search(r"\b(?:(?:change|set|make|increase|reduce|widen)\s+)?(?:the\s+)?(?:" + DIR + r"\s+)?road(?:'s)?\s+width\s+(?:to\s+|as\s+|=\s*|is\s+)?" + NUM + UNIT, t) \
        or re.search(r"\b(?:change|set|make)\s+(?:the\s+)?(?:" + DIR + r"\s+)?road\s+" + NUM + UNIT + r"\s+wide", t)
    if m and not road_handled:
        road_handled = True
        side = DIRS[m.group(1)] if m.group(1) else None
        width = L(m.group(2), m.group(3))
        ops.append(FlatOp(op="update_road", side=side, road_width_mm=width))
        notes.append(f"{'the ' + side + ' ' if side else 'the primary '}road width {width / 1000:.2f} m")

    # ---- plot size
    m = re.search(r"\bplot\s+(length|depth|width|breadth|frontage)\s+(?:from\s+" + NUM + UNIT + r"\s+)?to\s+" + NUM + UNIT, t)
    if m:
        which = m.group(1)
        new = L(m.group(4), m.group(5) or m.group(3))
        old = L(m.group(2), m.group(3) or m.group(5)) if m.group(2) else None
        if which in ("length", "depth"):
            ops.append(FlatOp(op="set_plot_size", length_mm=new, expected_from_mm=old))
        else:
            ops.append(FlatOp(op="set_plot_size", breadth_mm=new, expected_from_mm=old))
        notes.append(f"plot {which} → {m.group(4)} {_unit_name(m.group(5) or m.group(3), default_units)}")

    # ---- building position
    m = re.search(r"\bmove\s+(?:the\s+)?(?:building|house)\s+" + NUM + UNIT + r"\s+(?:away\s+)?from\s+(?:the\s+)?" + DIR + r"\s+(?:boundary|side|edge)", t)
    if m:
        side = DIRS[m.group(3)]
        dist = L(m.group(1), m.group(2))
        ops.append(FlatOp(op="set_boundary_distance", side=side, distance_mm=dist))
        notes.append(f"set the distance from the building's outer wall to the {side} boundary to {m.group(1)} "
                     f"{_unit_name(m.group(2), default_units)} (read as the resulting distance, not an extra movement)")
    else:
        m = re.search(r"\bmove\s+(?:the\s+)?(?:building|house)\s+(?:by\s+)?" + NUM + UNIT + r"\s+(?:towards?\s+(?:the\s+)?|to\s+the\s+)" + DIR, t)
        if m:
            ops.append(FlatOp(op="move_building", side=DIRS[m.group(3)], distance_mm=L(m.group(1), m.group(2))))

    # ---- main entrance
    m = re.search(r"\bmove\s+(?:the\s+)?(?:main\s+)?(?:entrance|entry|front door|main door)\s+(?:door\s+)?to\s+(?:the\s+)?" + DIR, t)
    if m:
        ops.append(FlatOp(op="move_main_entrance", side=DIRS[m.group(1)]))

    # ---- add a room beside another
    m = re.search(r"\badd\s+(?:a\s+|an\s+)?(staircase|stair|store(?:\s+room)?|study|prayer room|toilet|bathroom|work\s*area|work-area|utility(?:\s+area)?|car porch|porch|sit-?out)\s+(?:beside|next to|adjacent to|near)\s+" + ROOM +
                  r"(?:\s+on\s+the\s+" + DIR + r"\s+side)?$", t)
    if m:
        word = re.sub(r"\s+", " ", m.group(1).replace("-", " "))
        kind = {"stair": "staircase", "store room": "store", "prayer room": "prayer", "toilet": "bath", "bathroom": "bath", "work area": "work_area",
                "workarea": "work_area", "utility": "work_area", "utility area": "work_area", "car porch": "car_porch", "porch": "car_porch",
                "sit out": "sitout", "sitout": "sitout"}.get(word, word)
        ops.append(FlatOp(op="add_room_beside", room_type=kind, target_room=m.group(2).strip(),
                          side=DIRS[m.group(3)] if m.group(3) else None))

    # ---- room sizes (most specific first)
    sized = road_handled  # "set its width" / "road width" refer to the road, not a room
    NOT_ROOMS = {"its", "it", "road", "the road", "plot", "the plot", "building", "the building"}
    m = None if sized else re.search(r"\b(?:make|set|change|resize)\s+" + ROOM + r"\s+" + NUM + UNIT + r"\s+wide\s+and\s+" + NUM + UNIT + r"\s+long", t)
    if m:
        sized = True
        ops.append(FlatOp(op="set_room_length_width", room=m.group(1).strip(), breadth_mm=L(m.group(2), m.group(3) or m.group(5)),
                          length_mm=L(m.group(4), m.group(5))))
    if not sized:
        m = re.search(r"\b(?:make|set|change|resize|increase|reduce|decrease)\s+" + ROOM + r"(?:'s)?\s+(length|width|breadth)\s+(?:to|as)\s+" + NUM + UNIT, t)
        if m and m.group(1).strip() not in NOT_ROOMS and not m.group(1).strip().startswith("plot"):
            sized = True
            room, which, v = m.group(1).strip(), m.group(2), L(m.group(3), m.group(4))
            ops.append(FlatOp(op="set_room_length_width", room=room, **({"length_mm": v} if which == "length" else {"breadth_mm": v})))
    if not sized and not ops and site.plot_width_mm is None:
        m = re.search(r"\b(?:make|set|change|resize)\s+" + ROOM + r"\s+(?:to\s+)?(?:be\s+)?" + NUM + UNIT + r"\s*(?:by|x|×|\*)\s*" + NUM + UNIT, t)
        if m:
            sized = True
            u2 = m.group(5) or m.group(3)
            a, b = L(m.group(2), m.group(3) or u2), L(m.group(4), u2)
            ops.append(FlatOp(op="set_room_length_width", room=m.group(1).strip(), length_mm=max(a, b), breadth_mm=min(a, b)))
            notes.append(f"{m.group(1).strip()}: {m.group(2)} x {m.group(4)} {_unit_name(u2, default_units)} clear "
                         "(the larger figure along the room's longer side)")

    # ---- moving / swapping / renaming / locking rooms
    m = re.search(r"\bmove\s+" + ROOM + r"\s+(?:next to|beside|adjacent to|near)\s+" + ROOM + r"$", t)
    if m and not ops:
        ops.append(FlatOp(op="place_adjacent", room=m.group(1).strip(), target_room=m.group(2).strip()))
    m = re.search(r"\bswap\s+" + ROOM + r"\s+(?:and|with)\s+" + ROOM + r"$", t)
    if m:
        ops.append(FlatOp(op="swap_rooms", room=m.group(1).strip(), target_room=m.group(2).strip()))
    m = re.search(r"\brename\s+" + ROOM + r"\s+(?:to|as)\s+(.+)$", t)
    if m:
        ops.append(FlatOp(op="rename_room", room=m.group(1).strip(), name=text.strip().rstrip(".")[-len(m.group(2)):].strip()))
    m = re.search(r"\b(?:lock|keep|fix|freeze)\s+(?:the\s+)?(?:size of\s+|dimensions of\s+)?" + ROOM + r"(?:\s+(?:size|dimensions))?$", t)
    if m and not ops and gen is None and history is None:
        ops.append(FlatOp(op="lock_room", room=m.group(1).strip()))

    # sizes given together with a design request ("build a 2 bedroom house with living 16 by 10 feet, kitchen 10 by 16 feet")
    if gen is not None:
        found = []
        for mm in re.finditer(r"\b(master bedroom|bedroom(?: \d+)?|living(?: room)?|hall|dining(?: room| hall)?|kitchen|sit-?out|work area|"
                              r"common toilet|toilet|bathroom|staircase|store(?: room)?|study|prayer room|pooja room|puja room)\s+(?:of\s+|size\s+|is\s+|=\s*)?"
                              + NUM + UNIT + r"\s*(?:by|x|×|\*)\s*" + NUM + UNIT, t):
            word = mm.group(1)
            kind = ("bedroom" if "bedroom" in word else "living" if word in ("living", "living room", "hall") else "dining" if word.startswith("dining")
                    else "sitout" if word.startswith("sit") else "work_area" if word == "work area" else "bath" if word in ("toilet", "common toilet", "bathroom")
                    else "prayer" if word in ("prayer room", "pooja room", "puja room") else "store" if word.startswith("store") else word)
            u2 = mm.group(5) or mm.group(3)
            a_, b_ = L(mm.group(2), mm.group(3) or u2), L(mm.group(4), u2)
            found.append(RoomSize(name=word.title(), type=kind, length_mm=max(a_, b_), width_mm=min(a_, b_)))
        if found:
            req.room_sizes = found
            ops = [o for o in ops if o.op != "set_room_length_width"]
            notes.append("rooms kept at the sizes you gave: " + ", ".join(f"{r.name} {r.length_mm / 304.8:.1f} x {r.width_mm / 304.8:.1f} ft" for r in found))

    # vague size complaints: "the kitchen has less space", "kitchen is too small", "make the kitchen bigger"
    if not sized and not ops:
        m = (re.search(ROOM + r"\s+(?:has|is having|is|feels|looks)\s+(?:very\s+|too\s+)?(?:less|little|not enough|small|cramped|tight|congested)(?:\s+space)?\b", t)
             or re.search(r"\b(?:more|extra)\s+space\s+(?:for|in)\s+" + ROOM + r"(?:\s|$)", t)
             or re.search(r"\bmake\s+" + ROOM + r"\s+(?:bigger|larger|wider|more spacious)\b", t))
        if m:
            room = re.sub(r"^(?:change the layout|change layout|the layout|layout)[, ]*", "", m.group(1)).strip(" ,")
            room = re.sub(r".*\b(kitchen|living room|living|dining room|dining|bedroom \d|master bedroom|bedroom|sit-out|sitout|work area|toilet|staircase|store)$", r"\1", room)
            ops.append(FlatOp(op="move_edge", room=room, side=None, delta_mm=600.0))
            notes.append(f"make the {room} bigger by about 2 ft (600 mm); the engine picks a wall it can move. Adjust the amount if you want")
    if re.search(r"\b(?:change|redo|new|different|another|other)\s+(?:the\s+)?(?:layout|design|plan)s?\b|\blayout\s+(?:change|again)\b", t):
        if ops:
            notes.append("for a completely new layout instead, say 'give me new layouts'")
        elif gen is None:
            gen = GenerateRequest(count=3)
            notes.append("new layout options with the same rooms")

    if not sized and not ops:
        m = re.search(r"\b(?:increase|enlarge|expand|extend|widen|grow|make bigger)\s+" + ROOM +
                      r"(?:\s+by\s+" + NUM + UNIT + r")?"
                      r"(?:\s+(?:to the|towards the|on the)\s+(north|south|east|west))?"
                      r"(?:\s+(?:without changing|keeping|but keep)\s+(?:the\s+)?(.+?)(?:\s+(?:dimensions|sizes?|unchanged|the same))?)?$", t)
        if m:
            room = m.group(1).strip()
            delta = L(m.group(2), m.group(3)) if m.group(2) else 600.0
            side = {"north": "N", "south": "S", "east": "E", "west": "W"}.get(m.group(4) or "")
            keep = [k.strip() for k in re.split(r",|\band\b", m.group(5) or "") if k.strip()]
            ops.append(FlatOp(op="move_edge", room=room, side=side, delta_mm=delta, keep_unchanged=keep))
            if not m.group(2):
                notes.append(f"enlarge {room} by a proposed 600 mm (no amount was given - adjust before approving)")
            if side is None:
                notes.append(f"no side given for the {room}; the engine picks the first wall it can move without changing protected rooms")

    m = re.search(r"\badd\s+(?:a|an)?\s*(door|window|ventilator)\s+(?:to|in|on)\s+" + ROOM +
                  r"(?:\s+on the\s+(north|south|east|west)(?:\s+(?:side|wall))?)?$", t)
    if m:
        side = {"north": "N", "south": "S", "east": "E", "west": "W"}.get(m.group(3) or "", None)
        ops.append(FlatOp(op="add_opening", room=m.group(2).strip(), kind=m.group(1), side=side))
        if side is None:
            questions.append("Which wall (north, south, east or west on the drawing) should the opening go on? I placed it on the south wall for now.")

    # roof form
    if re.search(r"\b(?:hybrid|mixed|combination|flat\s+and\s+slop\w*|slop\w*\s+and\s+flat)\b.*\broof|\broof\w*\b.*\b(?:hybrid|mixed)\b", t):
        unsupported.append("a mixed flat + sloping roof (one roof type per house is drawn; choose flat, gable or hip)")
    elif re.search(r"\b(?:hip|hipped)\s+roof", t):
        req.roof_kind = "hip"
    elif re.search(r"\b(?:gable|gabled|sloping|sloped|slope|pitched|tiled|kerala)\s+(?:tiled\s+)?roof", t):
        req.roof_kind = "gable" if re.search(r"gable", t) else "hip"
    elif re.search(r"\bflat\s+(?:concrete\s+)?roof|\bbox\s+(?:type|model|style)", t):
        req.roof_kind = "flat"
    if req.roof_kind:
        notes.append(f"{req.roof_kind} roof")
    # features the generator does not draw: say so instead of silently leaving them out
    for pat, what in ((r"courtyard|nadumuttam|nalukettu|open[\s-]to[\s-]sky", "an open-to-sky courtyard (nadumuttam)"),
                      (r"basement|cellar", "a basement"), (r"split[\s-]level", "split levels"), (r"swimming pool|\bpool\b", "a swimming pool"),
                      (r"\blift\b|elevator", "a lift"), (r"mezzanine|double[\s-]height", "a mezzanine / double-height space")):
        if re.search(pat, t):
            unsupported.append(what)

    has_site = any(v is not None for v in site.model_dump().values())
    if not ops and gen is None and history is None and req.model_dump(exclude_none=True) == {} and not has_site:
        return AIPlan(reply="I could not map that to a supported drafting operation. " + HELP, questions=[])
    parts = []
    if notes:
        parts.append("Interpreted: " + "; ".join(notes) + ".")
    if ops:
        parts.append(f"Proposed {len(ops)} drafting operation(s); each is checked by the geometry engine before you approve it.")
    if gen:
        parts.append(f"I will generate {gen.count} layout option(s) with the updated requirements.")
    if unsupported:
        parts.append("Not supported yet, so the designs are drawn without it: " + "; ".join(unsupported) + ". Your engineer can add it to the drawing.")
    if has_site and not gen:
        parts.append("Approve to record these site details in the project.")
    if history:
        parts.append("Approve to carry this out.")
    return AIPlan(reply=" ".join(parts) or "Updated requirements.", questions=questions,
                  requirement_updates=req if req.model_dump(exclude_none=True) else None,
                  site_updates=site if has_site else None, generate=gen, operations=ops, history_action=history)
