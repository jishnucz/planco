// Mirrors backend/app/model/schema.py (canonical model) and derive.py output.
export type XY = [number, number];
export interface Point { x: number; y: number }
export type Side = "N" | "S" | "E" | "W";
export type Units = "ft-in" | "m";
export type RoomType =
  | "sitout" | "living" | "dining" | "kitchen" | "work_area" | "bedroom" | "bath" | "staircase"
  | "store" | "passage" | "car_porch" | "study" | "prayer" | "other";
export const ROOM_TYPES: RoomType[] = [
  "living", "dining", "kitchen", "work_area", "bedroom", "bath", "staircase", "sitout", "store",
  "passage", "car_porch", "study", "prayer", "other",
];
export type OpeningKind = "door" | "window" | "ventilator" | "opening";

export interface Room {
  id: string; name: string; type: RoomType; polygon: Point[]; locked: boolean; attached_to: string | null; stair_kind?: "u" | "l" | "straight" | null;
}
export interface Opening {
  id: string; kind: OpeningKind; room_id: string; edge: number; offset: number; width: number; height: number;
  sill_height: number; swing: "in" | "out"; hinge: "start" | "end"; source: "auto" | "user"; tag: string;
}
export interface Floor {
  id: string; name: string; level: number; elevation: number; floor_height: number; rooms: Room[];
  openings: Opening[]; dimensions: { id: string; p1: Point; p2: Point; offset: number }[];
  annotations: { id: string; position: Point; text: string; height: number }[]; columns: unknown[];
}
export interface RoomRequest { id: string; type: RoomType; name: string; clear_width: number | null; clear_depth: number | null; attached_bath: boolean }
export interface Model {
  schema_version: string;
  project: {
    name: string; client_name: string; location: string; designer_name: string; designer_registration: string; display_units: Units;
    dimension_style: "faces" | "centreline"; applicant_name: string; applicant_address: string; proposal: string; is_sample_data: boolean; rule_checks?: boolean; specification?: Record<string, string>; permit?: PermitRecord;
  };
  plot: {
    jurisdiction: string; location: { lat: number | null; lng: number | null; address: string }; boundary: Point[]; stated_area_m2: number | null; road_side: Side | null; road_width_m: number | null; north_angle_deg: number;
    survey_number: string; block_number: string; thandaper_number: string;
    nearest_building_no?: string; electric_post_no?: string; wind_from?: "" | "N" | "NE" | "E" | "SE" | "S" | "SW" | "W" | "NW"; village: string; taluk: string; district: string;
    neighbours: Record<string, string>; local_body_type: string; local_body_name: string;
    roads: Road[]; access_points: { id: string; kind: "gate" | "driveway"; side: Side; offset: number; width: number }[];
    services?: { id: string; kind: "well" | "septic_tank" | "soak_pit" | "waste_pit" | "rainwater_pit" | "swimming_pool"; center: Point; size_x: number; size_y: number; round: boolean; source: "auto" | "user" }[];
    trees?: { id: string; kind: "coconut" | "mango" | "frangipani"; center: Point; rotation_deg: number; source: "auto" | "user" }[];
    road_level_mm?: number | null;
    back_level_mm?: number | null;
    panchayat_category?: "I" | "II" | null;
    boundary_source: "user_entered" | "site_measured" | "survey_document" | "verified_survey";
    setbacks: { front: number | null; rear: number | null; left: number | null; right: number | null; verified: boolean; source: string };
    site_notes: string;
  };
  requirements: {
    bedrooms: number; attached_baths: number; common_baths: number; living: boolean; dining: boolean; kitchen: boolean; work_area: boolean;
    sitout: boolean; staircase: boolean; car_porch: boolean; store: boolean; floors: number; target_builtup_m2: number | null;
    budget_inr: number | null; staircase_near_entrance: boolean; adjacent_pairs: [string, string][]; accessibility_notes: string;
    room_requests: RoomRequest[]; preferences: string[];
  };
  building: { use: string; occupancy_group: string; walls: { exterior_thickness: number; interior_thickness: number; height: number }; floors: Floor[]; plinth_height: number; roof_type: string;
    roof: { kind: "flat" | "gable" | "hip"; pitch_deg: number; overhang: number; parapet: number; slab_thickness: number | null };
    estimate: EstimateSettings };
  assumptions: { id: string; category: string; text: string; resolved: boolean }[];
  review: Record<string, { status: string; note: string; reviewer: string; updated_at: string }>;
  generation: { generator: string; seed: number | null; alternative_label: string; score: number | null; conflicts: string[] };
  references: ImportedReference[];
}
export interface Road { id: string; name: string; side: Side; width: number; primary: boolean; source: string }
export interface EstimateSettings {
  floor_tile_waste_pct: number; wall_tile_waste_pct: number; paint_coats: number; bath_dado_height: number;
  kitchen_dado_height: number; skirting_height: number; ceiling_height: number | null; rates?: Record<string, number>; plinth_rate_sqft?: number | null;
}
export interface ImportedReference {
  id: string; filename: string; storage_key: string; sha256: string; units_to_mm: number; entity_counts: Record<string, number>;
  extents_mm: number[][] | null; offset: Point; visible: boolean;
}
export interface DerivedService {
  id: string; kind: "well" | "septic_tank" | "soak_pit" | "waste_pit" | "rainwater_pit" | "swimming_pool"; label: string; round: boolean; center: XY; size_x: number; size_y: number;
  polygon: XY[]; source: string;
}
export interface DerivedRoad { id: string; name: string; side: Side; width: number; primary: boolean; source: string;
  polygon: XY[] | null; label?: string; label_pos?: XY; label_angle?: number }
export interface QuantityItem { id: string; category: string; description: string; quantity: number; unit: string; method: string; includes: string; excludes: string; allowance: string; rate?: number | null; amount?: number | null }
export interface Quantities {
  items: QuantityItem[]; schedule: { mark: string; type: string; width_mm: number; height_mm: number; sill_mm: number; count: number; rooms: string }[];
  rooms: { floor: string; room: string; type: string; clear_width_mm: number; clear_depth_mm: number; floor_area_m2: number; perimeter_m: number; wall_tile_m2: number; paint_m2: number }[];
  settings: EstimateSettings; concrete_note: string; disclaimer: string;
  cost?: { total: number; priced_items: number; items: number; currency: string; note: string };
  panchayat?: PanchayatEstimate;
}
export interface PermitRecord {
  application_no: string; permit_no: string; issued: string | null; work_started: string | null; plinth_reported: string | null;
  completed: string | null; occupancy: string | null; building_no: string; tax_rate_m2: number | null;
  tax_zone: "prime" | "secondary" | "tertiary"; costly_floor: boolean; central_ac: boolean;
}
export interface PermitStatus {
  validity: { expires: string; days_left: number; expired: boolean; extension_fee: number; renewal_fee: number; note: string } | null;
  steps: { key: keyof PermitRecord; title: string; documents: string; form: string; time: string; source: string; done: boolean; value: string; next: boolean }[];
  next: string | null;
  property_tax: { plinth_m2: number; rate_m2: number | null; basic: number | null; deduction_pct: number; addition_pct: number; annual: number | null; roof: string; note: string };
}
export interface PanchayatEstimate {
  builtup_m2: number; builtup_sqft: number; rate_sqft: number | null; presets: Record<"basic" | "standard" | "premium", number>; cost: number | null;
  floors: { floor: string; plinth_m2: number; carpet_m2: number }[]; stages: { item: string; pct: number; amount: number | null }[];
  permit_fee: { rate_per_m2: number; amount: number; application_fee: number; exempt: boolean; applies: boolean; note: string; source: string }; cess: { pct: number; amount: number; applies: boolean; note: string }; note: string;
}
export interface CompareResult {
  summary: string; changes: { kind: string; change: string; name: string; before?: string; after?: string; area_delta_m2?: number; detail?: string; floor?: string }[];
  quantities: { item: string; unit: string; before: number; after: number; delta: number }[];
  totals: Record<string, number>; before: Derived; after: Derived;
}

export interface DerivedRoom {
  id: string; name: string; type: RoomType; polygon: XY[]; valid: boolean; locked: boolean; is_rect?: boolean;
  clear_area: number; clear_width: number; clear_depth: number; clear_rings: XY[][][]; label_pos: XY; label: string; furniture_turn?: number; area_label: string;
  floor_finish?: string | null; wall_colour?: string | null;  // interior choices (3D and pictures)
  stair?: { kind?: "u" | "l" | "straight"; flights?: XY[][][]; rails?: number[]; landings?: XY[][]; tread_lines: XY[][]; gap_lines: XY[][]; arrow: XY[]; fits: boolean; well?: XY[]; arrival?: XY; exit_dir?: XY; entry?: XY | null; lobby?: number };
}
export interface DerivedOpening {
  id: string; kind: OpeningKind; tag: string; room_id: string; other_room?: string | null; width: number; height: number;
  sill_height: number; start?: XY; end?: XY; inward?: XY; thickness?: number; valid: boolean; host_wall?: string;
  door?: { hinge: XY; closed: XY; leaf_end: XY; radius: number; start_angle: number; end_angle: number };
  glass_lines?: XY[][]; issues: Issue[];
}
export interface DerivedDim { id: string | null; p1: XY; p2: XY; dir: XY; distance: number; value: number; text: string; kind: string }
export interface DerivedFloor {
  floor_id: string; name: string; level: number;
  walls: { id: string; a: XY; b: XY; thickness: number; kind: string; rooms: string[] }[];
  wall_rings: XY[][][]; open_edges: { a: XY; b: XY; rooms: string[] }[]; openings: DerivedOpening[]; rooms: DerivedRoom[];
  dimensions: DerivedDim[]; annotations: { id: string; position: XY; text: string; height: number }[]; footprint_rings: XY[][][];
  furniture?: { id: string; kind: import("./house3d").FurnitureKind; position: XY; rotation_deg: number }[];
  areas: { enclosed_builtup: number; covered_open: number; total_builtup: number; carpet: number };
}
export interface Derived {
  floors: DerivedFloor[];
  site: {
    roads: DerivedRoad[]; access_points: { id: string; kind: string; side: Side; a: XY; b: XY; width: number }[]; boundary_source: string;
    services?: { items: DerivedService[]; distances: { from: string; to: string; m: number }[]; boundary_m: Record<string, number> };
    works?: SiteWorks;
    trees?: { id: string; kind: "coconut" | "mango" | "frangipani"; center: XY; rotation_deg: number; canopy: number; height: number; source: string }[];
  };
  plot: { boundary: XY[]; area: number; setbacks_measured: { sheet?: Record<string, number>; relative?: Record<string, number> } };
  totals: { builtup: number; carpet: number; ground_coverage: number; far: number | null; coverage_ratio: number | null };
}
export interface Issue { code: string; severity: "error" | "warning" | "info"; message: string; entity_ids: string[]; floor_id?: string | null }
export interface RuleResult {
  rule_id: string | null; title: string; category: string; status: "pass" | "fail" | "needs_info" | "requires_review" | "not_implemented";
  indicative: string | null; message: string; source: { document: string; clause: string; url: string } | null; verified: boolean;
  effective_date?: string; verification?: { status: string; verified_by: string; verified_on: string; notes: string };
}
export interface ReviewItemT {
  id: string; category: string; title: string; auto_status: "ok" | "attention" | "blocked" | "info"; detail: string;
  manual: { status: string; note: string; reviewer: string; updated_at: string };
}
export interface Suggestion {
  key: string; kind: "ventilation" | "terrace" | "door"; title: string; message: string; floor_id: string; room_ids: string[];
  proposal: { label: string; label_ml?: string; ops: Record<string, unknown>[] } | null; no_fix: string | null; dismissed: boolean;
  title_ml?: string; message_ml?: string; no_fix_ml?: string | null;
}
export interface VentilationRow {
  room_id: string; room: string; type: string; floor: string; floor_id: string; windows: number; ventilators: number; outside_openings: number;
  opening_area_m2: number; floor_area_m2: number; ratio: number; status: "ok" | "check" | "issue"; note: string;
}
export interface Analysis {
  derived: Derived; issues: Issue[]; suggestions?: Suggestion[]; ventilation?: VentilationRow[];
  rules: { results: RuleResult[]; counts: Record<string, number>; notes: string; compliance_claim: string; version: string; title?: string };
  completeness: { missing: { field: string; question: string; blocking: boolean }[]; conflicts: { field: string; message: string }[]; ready_to_generate: boolean };
  review: { items: ReviewItemT[]; resolved: number; total: number; statement: string };
  jurisdiction: { code: string; name: string; status: string; status_note: string; title: string;
    submission: { portal: string | null; url: string | null; verified: boolean; note: string; commonly_requested: string[]; commonly_requested_note: string };
    route?: { key: string; label: string; form: string; timeline: string; source: string; checklist: string[]; why: string; local_body_known: boolean;
      after_permit: string[] } } | null;
}
export interface Pack {
  code: string; name: string; status: string; status_note: string; districts: string[]; subdivision_label: string;
  local_bodies: { id: string; label: string; title_suffix: string; ruleset: string | null }[];
  parcel_fields: { key: "survey_number" | "block_number" | "thandaper_number"; label: string; title_prefix: string }[];
  defaults: Record<string, unknown>;
}
export interface DrawingReading {
  kind: "site_sketch" | "floor_plan" | "other"; units_seen: string; confidence: "low" | "medium" | "high";
  plot: { width_m: number | null; depth_m: number | null; side_ab_m: number | null; side_bc_m: number | null; side_cd_m: number | null;
    side_da_m: number | null; diagonal_ac_m: number | null; diagonal_bd_m: number | null; road_side: Side | null; road_width_m: number | null };
  setbacks: { front_m: number | null; rear_m: number | null; left_m: number | null; right_m: number | null };
  rooms: { name: string; type: RoomType; width_m: number | null; length_m: number | null; x_m: number | null; y_m: number | null; as_written: string;
    floor?: number; box?: number[] | null }[];
  house: { bedrooms: number | null; toilets: number | null; floors: number | null; width_m?: number | null; depth_m?: number | null };
  notes: string[]; unreadable: string[];
}
export interface SurveyResult { points: Point[]; area_m2: number; corner_angles_deg: number[]; check_misclosure_mm: number | null; warnings: string[] }
export interface ArtifactT { id: string; kind: "dxf" | "dwg" | "pdf" | "csv" | "package" | "source"; filename: string; revision: number; sha256: string; size: number; meta: Record<string, unknown>; created_at: string }
export interface ProjectPayload {
  id: string; name: string; revision: number; updated_at: string; model: Model; analysis: Analysis; artifacts: ArtifactT[]; results?: OpResultT[];
  history: { can_undo: boolean; can_redo: boolean; undo_label: string | null; redo_label: string | null };
  restored_version?: { number: number; label: string };
  share_token?: string | null;  // a read-only link for a client, when the owner made one
}
export interface OpResultT { ok: boolean; message: string; changed: string[]; created_id: string | null; new_errors: Issue[] }
export interface Alternative { label: string; score: number; conflicts: string[]; model: Model; derived: Derived; errors: number; warnings: number }
export interface AssistantResult {
  provider: string; reply: string; questions: string[]; conflicts: string[];
  operations: { ok: boolean; message: string | null; operation: Record<string, unknown> | null; flat: Record<string, unknown>; changed?: string[]; conflicts?: string[] }[];
  alternatives: Alternative[]; requirement_updates: Record<string, unknown> | null;
  site_updates: Record<string, unknown> | null; proposed_plot: Model["plot"] | null;
  history_action: "undo" | "redo" | "restore_previous_version" | null; error?: boolean;
}

/** Site works computed by the backend from the model (levels in mm above the site ground). */
export interface SiteWorks {
  levels: { ground_mm: number; road_mm: number; road_assumed: boolean; plinth_mm: number; porch_mm: number };
  plinth_rings: XY[][][];
  parking: { porch_floor_mm: number; road_level_mm: number; porch_ids: string[]; gate: [XY, XY] | null;
    driveway: { polygon: XY[]; from_porch: [XY, XY]; direction: XY; length_mm: number; slope?: number } | null;
    walkway?: { polygon: XY[]; to_room: string } | null; issues: Issue[] };
  roof: { kind: string; access: "stair" | "none"; stair_cabin: { polygon: XY[]; height: number; room_id: string; door?: [XY, XY] | null } | null;
    tank: { center: XY; diameter: number; stand: number; stand_height: number; height: number; clearance_mm: number; reachable: boolean; on_cabin?: boolean; base_mm?: number } | null;
    downpipes: XY[]; issues: Issue[]; terraces?: { floor: number; rings: XY[][] }[] };
}
