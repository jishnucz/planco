"""Canonical building-model schema.

All lengths are millimetres (float). The drawing coordinate system is a
right-handed plane: +X to the right, +Y up on the sheet. The plot's first
boundary vertex is normally the origin. Rooms are stored as wall-centreline
polygons in counter-clockwise order; clear (internal) dimensions are derived by
the geometry engine from wall thicknesses.

Every entity carries a stable ``id`` so edits never recreate unrelated objects.
"""
from __future__ import annotations

import uuid
from enum import Enum
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, Field

SCHEMA_VERSION = "1.0.0"


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


class Point(BaseModel):
    x: float
    y: float


class RoomType(str, Enum):
    sitout = "sitout"
    living = "living"
    dining = "dining"
    kitchen = "kitchen"
    work_area = "work_area"
    bedroom = "bedroom"
    bath = "bath"
    staircase = "staircase"
    store = "store"
    passage = "passage"
    car_porch = "car_porch"
    study = "study"
    prayer = "prayer"
    other = "other"


# Rooms that are roofed but not enclosed by full-height walls on their exterior sides.
OPEN_ROOM_TYPES = {RoomType.sitout, RoomType.car_porch}
HABITABLE_ROOM_TYPES = {RoomType.living, RoomType.dining, RoomType.bedroom, RoomType.study, RoomType.kitchen}
HUB_ROOM_TYPES = {RoomType.living, RoomType.dining, RoomType.passage}

Side = Literal["N", "S", "E", "W"]
DisplayUnits = Literal["ft-in", "m"]


class Setbacks(BaseModel):
    """Open-space distances from plot boundary to the building's outer face.

    ``front`` faces the road. ``left``/``right`` are as seen standing on the road
    facing the plot. ``None`` means not provided.
    """

    front: Optional[float] = None
    rear: Optional[float] = None
    left: Optional[float] = None
    right: Optional[float] = None
    verified: bool = False
    source: str = ""


DataSource = Literal["user_entered", "site_measured", "survey_document", "verified_survey"]


class Road(BaseModel):
    """A road along one side of the plot. Drawing a road records what the user
    entered; it does not establish the real road, its width or legal boundary."""

    id: str = Field(default_factory=lambda: new_id("RD"))
    name: str = "Road"
    side: Side
    width: float  # mm
    primary: bool = False  # the road the building fronts (sets plot.road_side)
    source: DataSource = "user_entered"


class AccessPoint(BaseModel):
    id: str = Field(default_factory=lambda: new_id("AP"))
    kind: Literal["gate", "driveway"] = "gate"
    side: Side
    offset: float = 0.0  # mm along that plot side, from its left end as seen from outside the plot
    width: float = 3000.0


ServiceKind = Literal["well", "septic_tank", "soak_pit", "waste_pit", "rainwater_pit", "swimming_pool"]


class SiteService(BaseModel):
    """Well, septic tank, soak pit or rainwater pit in the open yard (site plan / service plan).
    Sizes are drafting defaults, not a sanitary design."""

    id: str = Field(default_factory=lambda: new_id("SV"))
    kind: ServiceKind
    center: Point
    size_x: float  # mm; diameter for round items
    size_y: float
    round: bool = False
    source: Literal["auto", "user"] = "auto"


class SiteTree(BaseModel):
    """A tree in the yard (site plan and 3D). Placed automatically or by the user; never inside the house."""

    id: str = Field(default_factory=lambda: new_id("TR"))
    kind: Literal["coconut", "mango", "frangipani"] = "coconut"
    center: Point
    rotation_deg: float = 0.0
    source: Literal["auto", "user"] = "auto"


class Location(BaseModel):
    """Where the plot is, for orientation on a map (not a survey)."""

    lat: Optional[float] = None
    lng: Optional[float] = None
    address: str = ""


class Plot(BaseModel):
    jurisdiction: str = "IN-KL"
    location: Location = Field(default_factory=Location)  # jurisdiction pack code (state), see app/jurisdictions
    boundary: list[Point] = Field(default_factory=list)
    stated_area_m2: Optional[float] = None
    road_side: Optional[Side] = None
    road_width_m: Optional[float] = None
    north_angle_deg: float = 0.0  # angle of true north measured clockwise from sheet +Y
    survey_number: str = ""  # survey / re-survey number
    block_number: str = ""
    thandaper_number: str = ""  # TP No.
    nearest_building_no: str = ""  # KPBR rule 6(4)(ii): number of the nearest building and electric post
    electric_post_no: str = ""
    wind_from: Literal["", "N", "NE", "E", "SE", "S", "SW", "W", "NW"] = ""  # predominant wind, true compass; rule 6(4)(xi)
    village: str = ""
    taluk: str = ""
    district: str = ""
    neighbours: dict[str, str] = Field(default_factory=dict)  # sheet side -> "PROPERTY OF ..." label
    local_body_type: str = "unknown"  # an id defined by the jurisdiction pack, e.g. "panchayat"
    local_body_name: str = ""
    setbacks: Setbacks = Field(default_factory=Setbacks)
    roads: list[Road] = Field(default_factory=list)
    access_points: list[AccessPoint] = Field(default_factory=list)
    services: list[SiteService] = Field(default_factory=list)
    trees: list[SiteTree] = Field(default_factory=list)
    road_level_mm: Optional[float] = None  # road surface above (+) or below (-) the site ground; None = not surveyed, taken as level
    back_level_mm: Optional[float] = Field(default=None, ge=-20000, le=20000)
    panchayat_category: Optional[Literal["I", "II"]] = None  # KPBR village panchayat category (fees, coverage, FSI)  # ground at the back boundary above (+) or below (-) the road side
    boundary_source: DataSource = "user_entered"
    site_notes: str = ""


class RoomRequest(BaseModel):
    """A requested room with optional user-specified clear dimensions."""

    id: str = Field(default_factory=lambda: new_id("RQ"))
    type: RoomType
    name: str = ""
    clear_width: Optional[float] = None  # across frontage direction when generated
    clear_depth: Optional[float] = None
    attached_bath: bool = False


class Requirements(BaseModel):
    bedrooms: int = 2
    attached_baths: int = 1
    common_baths: int = 1
    living: bool = True
    dining: bool = True
    kitchen: bool = True
    work_area: bool = True
    sitout: bool = True
    staircase: bool = False
    car_porch: bool = False
    store: bool = False
    floors: int = 1
    target_builtup_m2: Optional[float] = None
    budget_inr: Optional[float] = None
    staircase_near_entrance: bool = False
    adjacent_pairs: list[tuple[str, str]] = Field(default_factory=list)  # room types/names that should share a wall
    accessibility_notes: str = ""
    room_requests: list[RoomRequest] = Field(default_factory=list)
    preferences: list[str] = Field(default_factory=list)


class WallSpec(BaseModel):
    exterior_thickness: float = 230.0
    interior_thickness: float = 115.0
    height: float = 3000.0


class Room(BaseModel):
    id: str = Field(default_factory=lambda: new_id("R"))
    name: str
    type: RoomType
    polygon: list[Point]
    locked: bool = False  # user-approved dimensions: edits must not change them
    attached_to: Optional[str] = None  # bath -> bedroom id
    floor_level_offset: float = 0.0
    stair_kind: Optional[Literal["u", "l", "straight"]] = None  # staircase only: None = dog-legged (u)
    furniture_turn: int = 0  # 3D furniture: the user turned it this many walls on from the automatic layout
    # interior choices for the 3D view and pictures (not a specification): None = by the room's use / the house's colour
    floor_finish: Optional[Literal["tile", "wet-tile", "wood", "red-oxide", "granite", "concrete"]] = None
    wall_colour: Optional[str] = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")


OpeningKind = Literal["door", "window", "ventilator", "opening"]


class Opening(BaseModel):
    """A door/window hosted on one edge of a room polygon.

    ``offset`` is measured along the wall centreline from the edge's start
    vertex to the near side of the opening.
    """

    id: str = Field(default_factory=lambda: new_id("O"))
    kind: OpeningKind
    room_id: str
    edge: int
    offset: float
    width: float
    height: float = 2100.0
    sill_height: float = 0.0
    swing: Literal["in", "out"] = "in"  # relative to room_id
    hinge: Literal["start", "end"] = "start"
    source: Literal["auto", "user"] = "auto"
    tag: str = ""  # schedule mark, e.g. D1 / W2 (auto-assigned when blank)


class Dimension(BaseModel):
    id: str = Field(default_factory=lambda: new_id("DIM"))
    p1: Point
    p2: Point
    offset: float = 600.0  # perpendicular offset of the dimension line


class Annotation(BaseModel):
    id: str = Field(default_factory=lambda: new_id("TXT"))
    position: Point
    text: str
    height: float = 200.0


class Column(BaseModel):
    id: str = Field(default_factory=lambda: new_id("C"))
    position: Point
    size_x: float = 230.0
    size_y: float = 230.0
    placeholder: bool = True  # not a structural design


FurnitureKind = Literal[
    "bed_double", "bed_single", "wardrobe", "bedside_table", "sofa", "armchair", "coffee_table", "tv_unit",
    "dining_table", "chair", "desk", "study_chair", "bookshelf", "plant", "rug", "bench", "fridge", "washing_machine",
]


class FurnitureItem(BaseModel):
    """A piece of furniture the user placed (plan symbol and 3D). A room holding any gets no automatic furniture."""

    id: str = Field(default_factory=lambda: new_id("FU"))
    kind: FurnitureKind
    position: Point  # centre, mm
    rotation_deg: float = 0.0  # 0: its front faces sheet -Y; counter-clockwise


class Floor(BaseModel):
    id: str = Field(default_factory=lambda: new_id("F"))
    name: str = "Ground Floor"
    level: int = 0
    elevation: float = 0.0
    floor_height: float = 3000.0
    rooms: list[Room] = Field(default_factory=list)
    openings: list[Opening] = Field(default_factory=list)
    dimensions: list[Dimension] = Field(default_factory=list)
    annotations: list[Annotation] = Field(default_factory=list)
    columns: list[Column] = Field(default_factory=list)
    furniture: list[FurnitureItem] = Field(default_factory=list)


class Building(BaseModel):
    use: str = "Residential - single family dwelling"
    occupancy_group: str = "A1"
    walls: WallSpec = Field(default_factory=WallSpec)
    floors: list[Floor] = Field(default_factory=lambda: [Floor()])
    plinth_height: float = 450.0
    roof_type: str = ""  # e.g. "RCC flat roof", "Sheet roof"
    roof: "Roof" = Field(default_factory=lambda: Roof())
    estimate: "EstimateSettings" = Field(default_factory=lambda: EstimateSettings())


class Roof(BaseModel):
    """Roof form for the 3D preview. Not a structural design."""

    kind: Literal["flat", "gable", "hip"] = "flat"
    pitch_deg: float = 25.0
    overhang: float = 600.0
    parapet: float = 900.0  # flat roofs
    slab_thickness: Optional[float] = None  # mm; concrete is estimated only when this is set explicitly


class EstimateSettings(BaseModel):
    """Documented assumptions for preliminary quantities (all editable)."""

    floor_tile_waste_pct: float = 5.0
    wall_tile_waste_pct: float = 8.0
    paint_coats: int = 2
    bath_dado_height: float = 2100.0
    kitchen_dado_height: float = 600.0
    skirting_height: float = 100.0
    ceiling_height: Optional[float] = None  # default: wall height
    # the user's own rate per unit for a quantity line (by item id), in rupees; the app has no prices of its own
    rates: dict[str, Annotated[float, Field(ge=0, le=1e7)]] = Field(default_factory=dict)
    plinth_rate_sqft: Optional[float] = Field(default=None, ge=0, le=100_000)  # the user's rate for the plinth-area estimate


class ImportedReference(BaseModel):
    """An imported CAD file kept unchanged as a reference underlay."""

    id: str = Field(default_factory=lambda: new_id("REF"))
    filename: str
    storage_key: str
    sha256: str
    units_to_mm: float = 1.0
    entity_counts: dict[str, int] = Field(default_factory=dict)
    extents_mm: Optional[list[list[float]]] = None
    offset: Point = Field(default_factory=lambda: Point(x=0, y=0))  # placement of the underlay in project coordinates
    visible: bool = True


DateText = Annotated[Optional[str], Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")]


class PermitRecord(BaseModel):
    """What happened after the application on K-SMART, as the user enters it (dates YYYY-MM-DD). Used for the permit's
    validity, the next step's checklist, the pre-filled follow-up forms and the property tax estimate."""

    application_no: str = Field(default="", max_length=60)
    permit_no: str = Field(default="", max_length=60)
    issued: DateText = None
    work_started: DateText = None
    plinth_reported: DateText = None
    completed: DateText = None
    occupancy: DateText = None
    building_no: str = Field(default="", max_length=40)
    # property tax (Form 2): the council's basic rate and the zone it notified for the area
    tax_rate_m2: Optional[float] = Field(default=None, ge=0, le=1000)
    tax_zone: Literal["prime", "secondary", "tertiary"] = "prime"
    costly_floor: bool = False  # granite / Italian marble / high-quality timber over more than 250 sq m
    central_ac: bool = False


class ProjectInfo(BaseModel):
    name: str = "Untitled project"
    client_name: str = ""
    location: str = ""
    designer_name: str = ""
    designer_registration: str = ""
    display_units: DisplayUnits = "ft-in"
    dimension_style: Literal["faces", "centreline"] = "faces"  # faces: wall / clear / wall chains (Kerala practice)
    applicant_name: str = ""
    applicant_address: str = ""  # multi-line: relation, house name, place, PIN
    proposal: str = "PROPOSED RESIDENTIAL BUILDING"
    is_sample_data: bool = False
    rule_checks: bool = True  # Kerala building-rule / K-SMART checks; switching them off never changes the drawings
    dismissed_findings: list[str] = Field(default_factory=list)  # suggestions the user chose not to act on
    # construction specification printed on the sheet (foundation, plinth, walls, roof, flooring, joinery); blank = for the engineer
    specification: dict[str, str] = Field(default_factory=dict)
    permit: PermitRecord = Field(default_factory=PermitRecord)


class Assumption(BaseModel):
    id: str = Field(default_factory=lambda: new_id("A"))
    category: str
    text: str
    resolved: bool = False


class ReviewItem(BaseModel):
    status: Literal["open", "resolved", "not_applicable"] = "open"
    note: str = ""
    reviewer: str = ""
    updated_at: str = ""


class GenerationInfo(BaseModel):
    generator: str = ""
    seed: Optional[int] = None
    alternative_label: str = ""
    score: Optional[float] = None
    conflicts: list[str] = Field(default_factory=list)


class BuildingModel(BaseModel):
    schema_version: str = SCHEMA_VERSION
    project: ProjectInfo = Field(default_factory=ProjectInfo)
    plot: Plot = Field(default_factory=Plot)
    requirements: Requirements = Field(default_factory=Requirements)
    building: Building = Field(default_factory=Building)
    assumptions: list[Assumption] = Field(default_factory=list)
    review: dict[str, ReviewItem] = Field(default_factory=dict)
    generation: GenerationInfo = Field(default_factory=GenerationInfo)
    references: list["ImportedReference"] = Field(default_factory=list)

    def floor(self, floor_id: Optional[str] = None) -> Floor:
        if floor_id is None:
            return self.building.floors[0]
        for f in self.building.floors:
            if f.id == floor_id:
                return f
        raise KeyError(f"Unknown floor {floor_id}")


Building.model_rebuild()
BuildingModel.model_rebuild()
