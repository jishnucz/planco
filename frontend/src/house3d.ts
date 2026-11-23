// Pure 3D geometry built from the derived building model (no rendering here).
// World plan coordinates are millimetres; heights are millimetres above ground.
import type { Derived, DerivedRoom, Model, RoomType, XY } from "./types";

export type FinishKind = "tile" | "wet-tile" | "wood" | "red-oxide" | "granite" | "concrete";
export interface Extrusion {
  kind: "wall" | "slab" | "plinth" | "parapet" | "roof-slab" | "finish"; rings: XY[][]; z0: number; z1: number; floor: number; finish?: FinishKind; room?: RoomType;
}
export interface Box {
  kind: "lintel" | "sill-wall" | "glass" | "door" | "main-door" | "step" | "landing" | "frame" | "chajja" | "pillar" | "beam" | "compound" | "gate"
    | "furniture" | "fan" | "car" | "tank" | "pipe" | "light" | "rail" // rail: a sloping handrail from (a, z0) to (b, z1)
    | "cladding" // feature cladding on a road-facing outside wall (shown only with a look that asks for it)
    | "retaining" // laterite retaining wall where a sloping yard meets the level pad cut for the house
    | "paint"; // a room's own wall paint: a thin coat on the inside faces of its walls
  clad?: "stone" | "wood";
  a: XY; b: XY; thickness: number; z0: number; z1: number; floor: number;
  color?: string; round?: boolean; // round: vertical cylinder of diameter `thickness` centred between a and b
  model?: string; face?: XY; // a 3D model fitted into this box, its front turned towards `face` (plan direction)
  wallLight?: boolean; // a light fixed on a wall: shown without a ceiling, glows at dusk without a lamp of its own
  roofPart?: boolean; // drawn only with the roof (stair-cabin door on the terrace)
  part?: boolean; // simple stand-in for a model; hidden once the models have loaded
}
/** Which on/off group in the 3D toolbar an object belongs to (architecture has none and is always shown). */
export const GROUP_OF: Partial<Record<Box["kind"], "furniture" | "car" | "services" | "lights">> = {
  furniture: "furniture", fan: "lights", car: "car", tank: "services", pipe: "services", light: "lights",
};
export interface RoofTri { kind: "roof" | "gable"; pts: [number, number, number][]; floor: number } // triangles in (x, y, z) mm; gable: the end wall
export interface Patch { kind: "road" | "yard" | "drive" | "mark"; ring: XY[]; z?: number[]; holes?: XY[][]; holeZ?: number[][] } // z: height of each ring point (mm)
export interface Label { text: string; at: XY; z: number; floor: number; walk?: { at: XY; look: XY } }  // walk: where to stand and what to face
export interface Service3D { kind: string; center: XY; size_x: number; size_y: number; round: boolean }
export interface HouseGeometry {
  extrusions: Extrusion[]; boxes: Box[]; roof: RoofTri[]; patches: Patch[]; labels: Label[]; services: Service3D[];
  bounds: [number, number, number, number]; height: number; notes: string[];
  trees: { kind: "coconut" | "mango" | "frangipani"; at: XY; rotation: number; height: number; z?: number }[];  // z: ground level there (mm)
  extra: Extrusion[]; // stair cabin on a flat roof (drawn with the roof)
}

const SLAB_DEFAULT = 150;  // mm, when the user has not set the slab thickness
const WAIST = 150;  // stair waist slab under the steps
const CLAD = 25;  // stone / timber cladding, mm proud of the wall face
const FRAME = 60; // window / door frame section
const CHAJJA = 600; // sunshade projection over exterior windows and doors
const COMPOUND_H = 1200;
// floor finishes commonly used in Kerala homes (preview colours only, not a specification)
const FINISH: Partial<Record<RoomType, FinishKind>> = {
  living: "tile", dining: "tile", passage: "tile", bedroom: "wood", kitchen: "granite", work_area: "wet-tile", bath: "wet-tile",
  sitout: "granite", car_porch: "concrete", staircase: "granite", store: "concrete", study: "wood", prayer: "wood", other: "tile",
};

const add = (p: XY, v: XY, k: number): XY => [p[0] + v[0] * k, p[1] + v[1] * k];
const dirOf = (a: XY, b: XY): XY => norm([b[0] - a[0], b[1] - a[1]]);

export function buildHouse(model: Model, derived: Derived): HouseGeometry {
  const SLAB = model.building.roof.slab_thickness || SLAB_DEFAULT;
  const extrusions: Extrusion[] = [];
  const boxes: Box[] = [];
  const roof: RoofTri[] = [];
  const patches: Patch[] = [];
  const labels: Label[] = [];
  const extra: Extrusion[] = [];
  const notes: string[] = ["Wall heights, slab thickness (150 mm), sunshades, finishes and the roof form are indicative values for the preview."];
  const plinth = model.building.plinth_height;
  const works = derived.site.works;
  const porchZ = works?.parking.porch_floor_mm ?? plinth;  // car porch floor: just above the ground, not on the house plinth
  const porchIds = new Set(works?.parking.porch_ids ?? []);
  let minx = Infinity, miny = Infinity, maxx = -Infinity, maxy = -Infinity;
  let top = 0;
  derived.floors.forEach((fd, i) => {
    const fl = model.building.floors[i];
    if (!fl) return;
    const z0 = (i === 0 ? plinth : plinth + fl.elevation);
    const wallH = Math.min(model.building.walls.height, fl.floor_height);
    for (const rings of fd.footprint_rings) {
      for (const [x, y] of rings[0]) { minx = Math.min(minx, x); miny = Math.min(miny, y); maxx = Math.max(maxx, x); maxy = Math.max(maxy, y); }
      // an upper slab is open over the staircase below, so the stair rises into this floor (not into concrete)
      const holes = i > 0 ? derived.floors[i - 1].rooms.filter((q) => q.type === "staircase" && q.clear_rings[0] && inRing(q.clear_rings[0][0][0], rings[0]))
        .map((q) => q.stair?.well ? [...q.stair.well, q.stair.well[0]] : q.clear_rings[0][0]) : [];
      if (i > 0 || !works?.plinth_rings.length) extrusions.push(i === 0 ? { kind: "plinth", rings, z0: 0, z1: plinth, floor: i } : { kind: "slab", rings: [shrink(rings[0], 20), ...rings.slice(1), ...holes], z0: z0 - SLAB, z1: z0, floor: i });
    }
    if (i === 0) for (const rings of works?.plinth_rings ?? []) extrusions.push({ kind: "plinth", rings, z0: 0, z1: plinth, floor: 0 });
    for (const rings of fd.wall_rings) extrusions.push({ kind: "wall", rings, z0, z1: z0 + wallH, floor: i });
    for (const r of fd.rooms) {
      const finish = (r.floor_finish as FinishKind | null | undefined) ?? FINISH[r.type] ?? "tile";
      if (i > 0 && r.type === "staircase") {  // stairwell: floor only where the stair below arrives (its lobby end)
        const below = derived.floors[i - 1].rooms.find((q) => q.type === "staircase" && q.stair?.well && r.clear_rings[0] && inRing(q.stair.well[0], r.polygon));
        if (below?.stair?.well && r.clear_rings[0]) {
          for (const piece of rectMinus(bbox(r.clear_rings[0][0]), bbox(below.stair.well))) {
            extrusions.push({ kind: "finish", rings: [rectRing(piece)], z0, z1: z0 + 15, floor: i, finish, room: r.type });
          }
        }
        labels.push({ text: r.name, at: r.label_pos, z: z0 + 30, floor: i, walk: stairWalk(r) });
        continue;
      }
      const fz = i === 0 && porchIds.has(r.id) ? porchZ : z0;
      for (const rings of r.clear_rings) extrusions.push({ kind: "finish", rings, z0: fz - (fz < z0 ? 15 : 0), z1: fz + (fz < z0 ? 0 : 15), floor: i, finish, room: r.type });
      labels.push({ text: r.name, at: r.label_pos, z: z0 + 30, floor: i, walk: stairWalk(r) });
    }
    const roomType = new Map(fd.rooms.map((r) => [r.id, r.type]));
    for (const o of fd.openings) {
      if (!o.start || !o.end || !o.valid) continue;
      const t = o.thickness ?? 230;
      const head = Math.min(o.sill_height + o.height, wallH);
      const d = dirOf(o.start, o.end);
      const sill = o.kind === "door" || o.kind === "opening" ? 0 : o.sill_height;
      if (head < wallH) boxes.push({ kind: "lintel", a: o.start, b: o.end, thickness: t, z0: z0 + head, z1: z0 + wallH, floor: i });
      if (o.kind !== "opening") {
        // frame: two jambs and a head (and a sill bar for windows)
        boxes.push({ kind: "frame", a: o.start, b: add(o.start, d, FRAME), thickness: 100, z0: z0 + sill, z1: z0 + head, floor: i });
        boxes.push({ kind: "frame", a: add(o.end, d, -FRAME), b: o.end, thickness: 100, z0: z0 + sill, z1: z0 + head, floor: i });
        boxes.push({ kind: "frame", a: o.start, b: o.end, thickness: 100, z0: z0 + head - FRAME, z1: z0 + head, floor: i });
      }
      if (o.kind === "window" || o.kind === "ventilator") {
        if (o.sill_height > 0) boxes.push({ kind: "sill-wall", a: o.start, b: o.end, thickness: t, z0, z1: z0 + o.sill_height, floor: i });
        boxes.push({ kind: "frame", a: o.start, b: o.end, thickness: 100, z0: z0 + sill, z1: z0 + sill + FRAME, floor: i });
        boxes.push({ kind: "glass", a: o.start, b: o.end, thickness: 20, z0: z0 + o.sill_height, z1: z0 + head, floor: i });
        if (o.kind === "window" && o.width >= 900) {  // centre mullion: two shutters
          const mid: XY = [(o.start[0] + o.end[0]) / 2, (o.start[1] + o.end[1]) / 2];
          boxes.push({ kind: "frame", a: add(mid, d, -FRAME / 2), b: add(mid, d, FRAME / 2), thickness: 80, z0: z0 + sill, z1: z0 + head, floor: i });
        }
      } else if (o.kind === "door" && o.door) {
        const main = o.width >= 1000 || (!o.other_room && roomType.get(o.room_id) === "living") || roomType.get(o.other_room ?? "") === "sitout";
        boxes.push({ kind: main ? "main-door" : "door", a: o.door.hinge, b: o.door.leaf_end, thickness: 35, z0, z1: z0 + Math.min(o.height, wallH), floor: i });
      }
      // sunshade (chajja) over openings in exterior walls, projecting outwards
      if (!o.other_room && o.inward && o.kind !== "opening" && roomType.get(o.room_id) !== "sitout") {
        const out: XY = [-o.inward[0], -o.inward[1]];
        const off = t / 2 + CHAJJA / 2;
        boxes.push({ kind: "chajja", a: add(add(o.start, d, -150), out, off), b: add(add(o.end, d, 150), out, off), thickness: CHAJJA,
          z0: z0 + head, z1: z0 + head + 75, floor: i });
      }
    }
    // feature cladding on the road-facing outside walls: stone on the ground floor, timber above, cut round doors and windows
    const front = OUT[(model.plot?.road_side as Side) ?? "S"] ?? OUT.S;
    for (const w of fd.walls) {
      const L = Math.hypot(w.b[0] - w.a[0], w.b[1] - w.a[1]);
      if (w.kind !== "exterior" || L < 600) continue;
      const u = dirOf(w.a, w.b);
      let n: XY = [u[1], -u[0]];
      const probe = add([(w.a[0] + w.b[0]) / 2, (w.a[1] + w.b[1]) / 2], n, w.thickness);
      if (fd.footprint_rings.some((r) => inRing(probe, r[0]))) n = [-n[0], -n[1]];  // point the normal out of the house
      if (n[0] * front[0] + n[1] * front[1] < 0.7) continue;
      const clad = i === 0 ? "stone" : "wood";
      const at = (t: number): XY => add(add(w.a, u, t), n, w.thickness / 2 + CLAD / 2);
      const along = (p: XY) => (p[0] - w.a[0]) * u[0] + (p[1] - w.a[1]) * u[1];
      const holes = fd.openings.filter((o) => o.valid && o.start && o.end && o.host_wall === w.id).map((o) => {
        const s = along(o.start!), e = along(o.end!);
        return { t0: Math.min(s, e), t1: Math.max(s, e), sill: o.kind === "window" || o.kind === "ventilator" ? o.sill_height : 0, head: Math.min(o.sill_height + o.height, wallH) };
      }).sort((p, q) => p.t0 - q.t0);
      const piece = (t0: number, t1: number, za: number, zb: number) => {
        if (t1 - t0 > 50 && zb - za > 50) boxes.push({ kind: "cladding", clad, a: at(t0), b: at(t1), thickness: CLAD, z0: z0 + za, z1: z0 + zb, floor: i, face: n });
      };
      let t = 0;
      for (const h of holes) {
        piece(t, h.t0, 0, wallH);
        piece(h.t0, h.t1, 0, h.sill);
        piece(h.t0, h.t1, h.head, wallH);
        t = Math.max(t, h.t1);
      }
      piece(t, L, 0, wallH);
    }
    // pillars and a beam along the open sides of sit-outs and porches
    const pillarAt = new Map<string, XY>();
    const lowPillar = new Set<string>();  // porch pillars stand on the drive level
    for (const e of fd.open_edges) {
      const L = Math.hypot(e.b[0] - e.a[0], e.b[1] - e.a[1]);
      if (L < 300) continue;
      for (const p of [e.a, e.b]) {
        const k = `${Math.round(p[0])},${Math.round(p[1])}`;
        pillarAt.set(k, p);
        if (i === 0 && e.rooms.some((id) => porchIds.has(id))) lowPillar.add(k);
      }
      const bd = dirOf(e.a, e.b);  // run the beam past both ends by half its width, so two beams meet in a full corner
      boxes.push({ kind: "beam", a: add(e.a, bd, -115), b: add(e.b, bd, 115), thickness: 230, z0: z0 + wallH - 300, z1: z0 + wallH, floor: i });
    }
    for (const [k, p] of pillarAt) {
      if (fd.wall_rings.some((w) => inRing(p, w[0]))) continue;  // the open edge ends at a wall: the wall carries the beam
      boxes.push({ kind: "pillar", a: [p[0] - 115, p[1]], b: [p[0] + 115, p[1]], thickness: 230, z0: lowPillar.has(k) ? 0 : z0, z1: z0 + wallH - 300, floor: i });
    }
    for (const r of fd.rooms) {
      if (!r.stair) continue;
      const st = r.stair;
      // each flight's tread lines in walking order (older saved data: they alternate between the two flights of a U stair)
      const flights = st.flights ?? [st.tread_lines.filter((_, k) => k % 2 === 0), st.tread_lines.filter((_, k) => k % 2 === 1).reverse()];
      const railSide = st.rails ?? [1, 0];
      const rise = fl.floor_height / Math.max(flights.reduce((t, f) => t + f.length, 0), 2);
      const tops: number[][] = [];  // per flight: the height of each step, in walking order
      const landZ: number[] = [];   // the landing (or floor) height after each flight
      let n = 0;
      for (const lines of flights) {
        const h: number[] = [];
        for (let k = 0; k < lines.length - 1; k++) {
          const l0 = lines[k], l1 = lines[k + 1];
          const mid0: XY = [(l0[0][0] + l0[1][0]) / 2, (l0[0][1] + l0[1][1]) / 2];
          const mid1: XY = [(l1[0][0] + l1[1][0]) / 2, (l1[0][1] + l1[1][1]) / 2];
          const width = Math.hypot(l0[1][0] - l0[0][0], l0[1][1] - l0[0][1]);
          n++;
          // concrete only one riser plus a 150 mm waist slab deep, not solid to the floor: the upper flight must not
          // stand as a wall beside the lower one, and a stacked stair above must leave headroom over the one below
          boxes.push({ kind: "step", a: mid0, b: mid1, thickness: width, z0: Math.max(z0, z0 + (n - 1) * rise - WAIST), z1: z0 + n * rise - 25, floor: i });
          // polished stone tread on each concrete step, so the steps read as steps
          boxes.push({ kind: "step", a: mid0, b: mid1, thickness: width, z0: z0 + n * rise - 25, z1: z0 + n * rise, floor: i, color: "#6f6862" });
          h.push(z0 + n * rise);
        }
        n++;
        tops.push(h);
        landZ.push(z0 + n * rise);
      }
      (st.landings ?? []).forEach((ring, k) => {  // landing k comes after flight k
        const [x0, y0, x1, y1] = bbox(ring), zl = landZ[k];
        const [a, b, t]: [XY, XY, number] = x1 - x0 >= y1 - y0 ? [[x0, (y0 + y1) / 2], [x1, (y0 + y1) / 2], y1 - y0] : [[(x0 + x1) / 2, y0], [(x0 + x1) / 2, y1], x1 - x0];
        boxes.push({ kind: "landing", a, b, thickness: t, z0: Math.max(z0, zl - WAIST), z1: zl, floor: i });
      });
      // handrail on the open side of each flight, with a post on every second step
      flights.forEach((lines, f) => {
        const h = tops[f], side = railSide[f] ?? 1;
        if (lines.length < 2) return;
        boxes.push({ kind: "rail", a: lines[0][side], b: lines[lines.length - 1][side], thickness: 50, z0: h[0] + 900, z1: h[h.length - 1] + 900, floor: i, color: "#3a3f44" });
        lines.slice(0, -1).forEach((l, k) => {
          if (k % 2) return;
          boxes.push({ kind: "rail", a: l[side], b: l[side], thickness: 30, z0: h[k], z1: h[k] + 900, floor: i, color: "#3a3f44" });
        });
        // the rail turns across the landing to the next flight's rail, so the flights' rails read as one rail
        const next = flights[f + 1];
        if (!next?.length) return;
        const ta = lines[lines.length - 1][side], tb = next[0][railSide[f + 1] ?? 1], zt = h[h.length - 1] + 900;
        if (Math.hypot(ta[0] - tb[0], ta[1] - tb[1]) > 50) boxes.push({ kind: "rail", a: ta, b: tb, thickness: 50, z0: zt, z1: zt, floor: i, color: "#3a3f44" });
        boxes.push({ kind: "rail", a: ta, b: ta, thickness: 50, z0: zt - 900, z1: zt, floor: i, color: "#3a3f44" });
      });
    }
    if (i === 0) boxes.push(...entranceSteps(fd, plinth, model.plot?.road_side ?? "S"));
    boxes.push(...placedFurniture(fd.furniture, z0, i));
    for (const r of fd.rooms) if (r.valid && !hasPlaced(r, fd.furniture)) boxes.push(...furnish(r, fd.openings, i === 0 && porchIds.has(r.id) ? porchZ : z0, wallH, i, fd.open_edges, (model.plot?.road_side as Side) ?? "S"));
    for (const r of fd.rooms) if (r.valid && r.wall_colour) boxes.push(...paintCoat(r, fd.openings, i === 0 && porchIds.has(r.id) ? porchZ : z0, wallH, i));
    top = Math.max(top, z0 + wallH);
  });
  // terraces: parts of a lower floor with no floor above get a flat roof and a parapet
  for (const tr of works?.roof.terraces ?? []) {
    const fl = model.building.floors[tr.floor];
    if (!fl) continue;
    const zt = (tr.floor === 0 ? plinth : plinth + fl.elevation) + Math.min(model.building.walls.height, fl.floor_height);
    extrusions.push({ kind: "roof-slab", rings: tr.rings, z0: zt, z1: zt + SLAB, floor: tr.floor });
    // parapet only on the open edges: not along the wall of the floor above (it would cross its doors and windows)
    const above = derived.floors[tr.floor + 1]?.footprint_rings.map((r) => r[0]) ?? [];
    const ring = tr.rings[0];
    for (let k = 0; k + 1 < ring.length; k++) {
      const a = ring[k], b = ring[k + 1];
      const L = Math.hypot(b[0] - a[0], b[1] - a[1]);
      if (L < 50) continue;
      const d = dirOf(a, b);
      const mid: XY = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      let n: XY = [-d[1], d[0]];  // towards the terrace
      if (!inRing([mid[0] + n[0] * 50, mid[1] + n[1] * 50], ring)) n = [-n[0], -n[1]];
      const out: XY = [mid[0] - n[0] * 150, mid[1] - n[1] * 150];
      if (above.some((r) => inRing(out, r))) continue;  // the floor above stands on this edge
      const a2 = add(a, n, 57.5);
      extrusions.push({ kind: "parapet", rings: [rectAlong(a2, d, -57.5, L + 57.5, 57.5)], z0: zt + SLAB, z1: zt + SLAB + 1000, floor: tr.floor });
    }
  }
  // roof over the top floor
  const lastIdx = derived.floors.length - 1;
  const last = derived.floors[lastIdx];
  const rf = model.building.roof;
  if (last) {
    const z = top;
    if (rf.kind === "flat") {
      for (const rings of last.footprint_rings) {
        // the roof slab projects 450 mm past the walls as a sunshade band, as usual on Kerala flat roofs
        const well = works?.roof.stair_cabin ? last.rooms.filter((q) => q.type === "staircase" && q.clear_rings[0])
          .map((q) => q.stair?.well ? [...q.stair.well, q.stair.well[0]] : q.clear_rings[0][0]) : [];
        extrusions.push({ kind: "roof-slab", rings: [shrink(rings[0], -450), ...well], z0: z, z1: z + SLAB, floor: lastIdx });
        extrusions.push({ kind: "parapet", rings: [rings[0], shrink(rings[0], 115)], z0: z + SLAB, z1: z + SLAB + rf.parapet, floor: lastIdx });
      }
    } else if (isFinite(minx)) {
      const o = rf.overhang;
      const x0 = minx - o, x1 = maxx + o, y0 = miny - o, y1 = maxy + o;
      const alongX = x1 - x0 >= y1 - y0;
      const half = alongX ? (y1 - y0) / 2 : (x1 - x0) / 2;
      const rise = Math.tan((rf.pitch_deg * Math.PI) / 180) * half;
      const zr = z + rise;
      const P = (x: number, y: number, zz: number): [number, number, number] => [x, y, zz];
      // a gable end is wall: on the wall line (not out at the roof's edge), from the wall top up to the underside of the
      // roof, which overhangs past it; `at(s, z)` places a point along the end wall
      const gableWall = (at: (s: number, zz: number) => [number, number, number], s0: number, s1: number, sm: number) => {
        const eave = z + Math.tan((rf.pitch_deg * Math.PI) / 180) * o;  // the roof's height over the wall line
        const [a, b, c, d, e] = [at(s0, z), at(s1, z), at(s1, eave), at(sm, zr), at(s0, eave)];
        roof.push({ kind: "gable", pts: [a, b, c], floor: lastIdx }, { kind: "gable", pts: [a, c, d], floor: lastIdx }, { kind: "gable", pts: [a, d, e], floor: lastIdx });
      };
      if (alongX) {
        const ym = (y0 + y1) / 2;
        const inset = rf.kind === "hip" ? half : 0;
        const r0 = P(x0 + inset, ym, zr), r1 = P(x1 - inset, ym, zr);
        roof.push({ kind: "roof", pts: [P(x0, y0, z), P(x1, y0, z), r1], floor: lastIdx }, { kind: "roof", pts: [P(x0, y0, z), r1, r0], floor: lastIdx });
        roof.push({ kind: "roof", pts: [P(x1, y1, z), P(x0, y1, z), r0], floor: lastIdx }, { kind: "roof", pts: [P(x1, y1, z), r0, r1], floor: lastIdx });
        if (rf.kind === "hip") roof.push({ kind: "roof", pts: [P(x0, y1, z), P(x0, y0, z), r0], floor: lastIdx }, { kind: "roof", pts: [P(x1, y0, z), P(x1, y1, z), r1], floor: lastIdx });
        else for (const x of [minx, maxx]) gableWall((y, zz) => P(x, y, zz), miny, maxy, ym);
      } else {
        const xm = (x0 + x1) / 2;
        const inset = rf.kind === "hip" ? half : 0;
        const r0 = P(xm, y0 + inset, zr), r1 = P(xm, y1 - inset, zr);
        roof.push({ kind: "roof", pts: [P(x1, y0, z), P(x1, y1, z), r1], floor: lastIdx }, { kind: "roof", pts: [P(x1, y0, z), r1, r0], floor: lastIdx });
        roof.push({ kind: "roof", pts: [P(x0, y1, z), P(x0, y0, z), r0], floor: lastIdx }, { kind: "roof", pts: [P(x0, y1, z), r0, r1], floor: lastIdx });
        if (rf.kind === "hip") roof.push({ kind: "roof", pts: [P(x0, y0, z), P(x1, y0, z), r0], floor: lastIdx }, { kind: "roof", pts: [P(x1, y1, z), P(x0, y1, z), r1], floor: lastIdx });
        else for (const y of [miny, maxy]) gableWall((x, zz) => P(x, y, zz), minx, maxx, xm);
      }
      notes.push(`${rf.kind === "hip" ? "Hip" : "Gable"} roof at ${rf.pitch_deg}° with ${rf.overhang} mm overhang drawn over the footprint's bounding rectangle (concept only, not a roof design).`);
    }
  }
  // site: plot ground, compound wall with gate openings, roads
  const plot = derived.plot.boundary;
  if (plot.length >= 3) {
    const back = model.plot?.back_level_mm ?? 0;  // a sloping plot: the yard rises (or falls) evenly from the road side
    const ring: XY[] = [...plot, plot[0]];
    const roadSide = (model.plot?.road_side as Side) ?? "S";
    if (!back) patches.push({ kind: "yard", ring });
    else {
      // the house stands on a level pad cut (or filled) into the slope, 1.2 m round the ground floor; the slope starts at its edge,
      // held by a stepped laterite retaining wall. shortcut: the pad is a rectangle; the compound wall does not follow the slope
      const fp = derived.floors[0]?.footprint_rings.flatMap((r) => r[0]) ?? [];
      const [px0, py0, px1, py1] = bbox(plot);
      const [hx0, hy0, hx1, hy1] = fp.length ? bbox(fp) : [px0, py0, px0, py0];
      const pad: XY[] = [[Math.max(hx0 - 1200, px0 + 50), Math.max(hy0 - 1200, py0 + 50)], [Math.min(hx1 + 1200, px1 - 50), Math.max(hy0 - 1200, py0 + 50)],
        [Math.min(hx1 + 1200, px1 - 50), Math.min(hy1 + 1200, py1 - 50)], [Math.max(hx0 - 1200, px0 + 50), Math.min(hy1 + 1200, py1 - 50)]];
      const lv = (p: XY) => groundLevel(plot, roadSide, back, p);
      patches.push({ kind: "yard", ring, z: ring.map(lv), holes: [pad], holeZ: [pad.map(lv)] });
      patches.push({ kind: "yard", ring: [...pad, pad[0]], z: [0, 0, 0, 0, 0] });
      pad.forEach((a, k) => {
        const b = pad[(k + 1) % 4], n = 6;
        for (let j = 0; j < n; j++) {  // short pieces, each as high as the ground at its middle: a stepped wall along the slope
          const p0: XY = [a[0] + (b[0] - a[0]) * j / n, a[1] + (b[1] - a[1]) * j / n], p1: XY = [a[0] + (b[0] - a[0]) * (j + 1) / n, a[1] + (b[1] - a[1]) * (j + 1) / n];
          const h = lv([(p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2]);
          if (Math.abs(h) > 50) boxes.push({ kind: "retaining", a: p0, b: p1, thickness: 230, z0: Math.min(0, h), z1: Math.max(0, h), floor: 0 });
        }
      });
    }
    const gates: { a: XY; b: XY }[] = [...derived.site.access_points];
    if (!gates.length && works?.parking.gate) gates.push({ a: works.parking.gate[0], b: works.parking.gate[1] });
    const road = OUT[(model.plot?.road_side as Side) ?? "S"] ?? OUT.S;
    if (!gates.length) {
      // the edge facing the road; the gate lines up with the car porch, else the sit-out, else the middle of the edge
      let bestK = -1, bestDot = 0.7;
      const ccw = plot.reduce((acc, p, k) => { const q = plot[(k + 1) % plot.length]; return acc + p[0] * q[1] - q[0] * p[1]; }, 0) > 0;
      for (let k = 0; k < plot.length; k++) {
        const e = dirOf(plot[k], plot[(k + 1) % plot.length]);
        const n: XY = ccw ? [e[1], -e[0]] : [-e[1], e[0]];  // outward normal of this boundary edge
        const dot = n[0] * road[0] + n[1] * road[1];
        if (dot > bestDot) { bestDot = dot; bestK = k; }
      }
      if (bestK >= 0) {
        const a = plot[bestK], b = plot[(bestK + 1) % plot.length], d = dirOf(a, b), L = Math.hypot(b[0] - a[0], b[1] - a[1]);
        const rooms0 = derived.floors[0]?.rooms ?? [];
        const target = rooms0.find((r) => r.type === "car_porch") ?? rooms0.find((r) => r.type === "sitout");
        const w = rooms0.some((r) => r.type === "car_porch") ? 3600 : 1500;
        let c = L / 2;
        if (target) { const [p0, q0, p1, q1] = bbox(target.polygon); c = ((p0 + p1) / 2 - a[0]) * d[0] + ((q0 + q1) / 2 - a[1]) * d[1]; }
        c = Math.min(Math.max(c, w / 2 + 400), L - w / 2 - 400);
        if (L > w + 800) gates.push({ a: add(a, d, c - w / 2), b: add(a, d, c + w / 2) });
      }
    }
    for (let k = 0; k < plot.length; k++) {
      const a = plot[k], b = plot[(k + 1) % plot.length];
      const L = Math.hypot(b[0] - a[0], b[1] - a[1]);
      const d = dirOf(a, b);
      // gaps where a gate lies on this boundary edge
      const gaps: [number, number][] = [];
      for (const g of gates) {
        const s0 = (g.a[0] - a[0]) * d[0] + (g.a[1] - a[1]) * d[1], s1 = (g.b[0] - a[0]) * d[0] + (g.b[1] - a[1]) * d[1];
        const off = Math.abs((g.a[0] - a[0]) * -d[1] + (g.a[1] - a[1]) * d[0]);
        if (off < 300 && Math.max(s0, s1) > 0 && Math.min(s0, s1) < L) gaps.push([Math.max(0, Math.min(s0, s1)), Math.min(L, Math.max(s0, s1))]);
      }
      gaps.sort((p, q) => p[0] - q[0]);
      let s = 0;
      for (const [g0, g1] of [...gaps, [L, L] as [number, number]]) {
        if (g0 - s > 50) boxes.push({ kind: "compound", a: add(a, d, s), b: add(a, d, g0), thickness: 200, z0: 0, z1: COMPOUND_H, floor: 0 });
        if (g1 > g0) {
          boxes.push({ kind: "gate", a: add(a, d, g0 + 175), b: add(a, d, g1 - 175), thickness: 50, z0: 0, z1: COMPOUND_H, floor: 0 });
          for (const p of [g0, g1]) boxes.push({ kind: "compound", a: add(a, d, p - 175), b: add(a, d, p + 175), thickness: 350, z0: 0, z1: COMPOUND_H + 300, floor: 0 });
        }
        s = Math.max(s, g1);
      }
    }
    notes.push("Compound wall (1.2 m) drawn on the plot boundary for the preview only.");
  }
  const roadZ = works?.levels.road_mm ?? 0;
  for (const r of derived.site.roads) {
    if (!r.polygon || r.polygon.length < 3) continue;
    patches.push({ kind: "road", ring: [...r.polygon, r.polygon[0]], z: r.polygon.map(() => roadZ) });
    // dashed white centre line along the road (3 m dashes, 1.5 m gaps, 150 mm wide)
    const [x0, y0, x1, y1] = bbox(r.polygon);
    const alongX = x1 - x0 >= y1 - y0;
    const c = alongX ? (y0 + y1) / 2 : (x0 + x1) / 2;
    for (let t = (alongX ? x0 : y0) + 750; t + 3000 <= (alongX ? x1 : y1); t += 4500) {
      const dash: XY[] = alongX ? [[t, c - 75], [t + 3000, c - 75], [t + 3000, c + 75], [t, c + 75], [t, c - 75]]
        : [[c - 75, t], [c + 75, t], [c + 75, t + 3000], [c - 75, t + 3000], [c - 75, t]];
      patches.push({ kind: "mark", ring: dash, z: dash.map(() => roadZ + 8) });
    }
  }
  const dw = works?.parking.driveway;
  if (dw && dw.polygon.length >= 3) {
    const [a, b] = dw.from_porch, n = dw.direction, len = Math.max(dw.length_mm, 1);
    const zAt = (p: XY) => { const t = Math.min(Math.max(((p[0] - a[0]) * n[0] + (p[1] - a[1]) * n[1]) / len, 0), 1); return porchZ - 15 + (roadZ - porchZ + 15) * t; };
    patches.push({ kind: "drive", ring: dw.polygon, z: dw.polygon.map(zAt) });
    void b;
    if (works?.levels.road_assumed) notes.push("Road and site are taken as level (no survey levels entered).");
  }
  const walk = works?.parking.walkway;
  if (walk && walk.polygon.length >= 3) patches.push({ kind: "drive", ring: walk.polygon, z: walk.polygon.map(() => 0) });
  const services: Service3D[] = (derived.site.services?.items ?? []).map((s) => ({ kind: s.kind, center: s.center, size_x: s.size_x, size_y: s.size_y, round: s.round }));
  if (isFinite(minx) && last) {
    // rainwater down pipes where the backend put them (back corners, or next to the rainwater pit)
    for (const p of works?.roof.downpipes ?? []) {
      // where an upper floor is set back, its pipe discharges onto the lower roof instead of running down through the rooms
      const below = derived.floors.slice(0, -1).map((f, k) => [[-200, -200], [200, -200], [200, 200], [-200, 200]].every(([dx, dy]) => f.footprint_rings.some((r) => inRing([p[0] + dx, p[1] + dy], r[0]))) ? k : -1).filter((k) => k >= 0);
      const k = below.length ? Math.max(...below) : -1, fk = model.building.floors[k];
      const zp = fk ? (k === 0 ? plinth : plinth + fk.elevation) + Math.min(model.building.walls.height, fk.floor_height) + SLAB : 0;
      boxes.push({ kind: "pipe", a: p, b: p, thickness: 110, z0: zp, z1: top + SLAB, floor: 0, color: "#9aa0a6", round: true });
    }
    const z = top + SLAB;
    const cab = works?.roof.stair_cabin;
    if (cab && rf.kind === "flat") {  // stair head room ("mumty") over the staircase, so the roof and tank can be reached
      // hollow cabin (the stair arrives inside), walls 230 thick on the outline, with a doorway where the door is
      for (let k = 0; k < cab.polygon.length; k++) {
        const a = cab.polygon[k], b = cab.polygon[(k + 1) % cab.polygon.length];
        const d = dirOf(a, b), L = Math.hypot(b[0] - a[0], b[1] - a[1]);
        const at = (q: XY) => (q[0] - a[0]) * d[0] + (q[1] - a[1]) * d[1];
        const off = (q: XY) => Math.abs((q[0] - a[0]) * d[1] - (q[1] - a[1]) * d[0]);
        const spans: [number, number][] = [[-115, L + 115]];
        if (cab.door && off(cab.door[0]) < 50 && off(cab.door[1]) < 50) {
          const [t0, t1] = [at(cab.door[0]), at(cab.door[1])].sort((m, n) => m - n);
          spans.splice(0, 1, [-115, t0], [t1, L + 115]);
          extra.push({ kind: "wall", rings: [rectAlong(a, d, t0, t1, 115)], z0: z + 2100, z1: z + cab.height, floor: lastIdx });  // over the door
        }
        for (const [t0, t1] of spans) if (t1 - t0 > 1) extra.push({ kind: "wall", rings: [rectAlong(a, d, t0, t1, 115)], z0: z, z1: z + cab.height, floor: lastIdx });
      }
      extra.push({ kind: "roof-slab", rings: [shrink([...cab.polygon, cab.polygon[0]], -300)], z0: z + cab.height, z1: z + cab.height + SLAB, floor: lastIdx });
      if (cab.door) {  // door from the stair cabin onto the terrace
        // the leaf stands open, swung out onto the terrace from its hinge, so the way out is plain to see
        const [hx, hy] = cab.door[0], [ex, ey] = cab.door[1];
        const [cx0, cy0, cx1, cy1] = bbox(cab.polygon);
        let nx = -(ey - hy), ny = ex - hx;
        const len = Math.hypot(nx, ny) || 1;
        nx /= len; ny /= len;
        if ((hx + nx * 100 - (cx0 + cx1) / 2) * nx + (hy + ny * 100 - (cy0 + cy1) / 2) * ny < 0) { nx = -nx; ny = -ny; }
        boxes.push({ kind: "door", a: [hx + nx * 60, hy + ny * 60], b: [hx + nx * 900, hy + ny * 900], thickness: 40, z0: z, z1: z + 2100, floor: lastIdx, roofPart: true });
        boxes.push({ kind: "frame", a: cab.door[0], b: cab.door[1], thickness: 280, z0: z + 2100, z1: z + 2160, floor: lastIdx, roofPart: true });
      }
    }
    const tank = works?.roof.tank;
    if (tank && rf.kind === "flat") {  // 1000 litre tank on a stand, with working space round it (checked by the backend)
      const c = tank.center;
      const zb = z + (tank.on_cabin ? tank.base_mm ?? 0 : 0);  // on the stair cabin roof when it stands there (the highest point)
      boxes.push({ kind: "tank", a: [c[0] - tank.stand / 2, c[1]], b: [c[0] + tank.stand / 2, c[1]], thickness: tank.stand, z0: zb, z1: zb + tank.stand_height, floor: lastIdx, color: "#c9c3b8" });
      boxes.push({ kind: "tank", a: c, b: c, thickness: tank.diameter, z0: zb + tank.stand_height, z1: zb + tank.stand_height + tank.height, floor: lastIdx, color: "#23272b", round: true });
      if (cab && !tank.on_cabin) {  // supply pipe from the tank to the stair cabin wall, then down inside
        const [p0, q0, p1, q1] = bbox(cab.polygon);
        const tgt: XY = [Math.min(Math.max(c[0], p0), p1), Math.min(Math.max(c[1], q0), q1)];
        boxes.push({ kind: "pipe", a: c, b: tgt, thickness: 60, z0: z + 120, z1: z + 180, floor: lastIdx, color: "#9aa0a6", roofPart: true });
      }
    }
    notes.push("Water tank, pipes, furniture, trees and the car are illustrative.");
  }
  const backLv = model.plot?.back_level_mm ?? 0;
  const trees = (derived.site.trees ?? []).map((t) => ({ kind: t.kind, at: t.center, rotation: t.rotation_deg, height: t.height,
    z: backLv && plot.length >= 3 ? groundLevel(plot, (model.plot?.road_side as Side) ?? "S", backLv, t.center) : 0 }));
  return { extrusions, boxes, roof, patches, labels, services, bounds: [minx, miny, maxx, maxy], height: top, notes, trees, extra };
}

function bbox(ring: XY[]): [number, number, number, number] {
  const xs = ring.map((p) => p[0]), ys = ring.map((p) => p[1]);
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}

type Rect = [number, number, number, number];

/** For a staircase: stand at its doorway (in the lobby, or just outside when the steps start at the door), facing up the first flight. */
function stairWalk(r: DerivedRoom): { at: XY; look: XY } | undefined {
  const st = r.stair;
  if (!st?.entry || st.tread_lines.length < 1) return undefined;
  const [x0, y0, x1, y1] = bbox(r.polygon);
  // the doorway lies on one of the room's walls: step out through that wall
  const [ex, ey] = st.entry;
  const sides: [number, XY][] = [[Math.abs(ex - x0), [-1, 0]], [Math.abs(ex - x1), [1, 0]], [Math.abs(ey - y0), [0, -1]], [Math.abs(ey - y1), [0, 1]]];
  const n = sides.sort((p, q) => p[0] - q[0])[0][1];
  // a lobby at least 0.9 m deep: stand in it; otherwise the steps start at the doorway, so stand just outside it
  const inside = (st.lobby ?? 0) >= 900;
  const at: XY = inside ? [st.entry[0] - n[0] * 700, st.entry[1] - n[1] * 700] : [st.entry[0] + n[0] * 700, st.entry[1] + n[1] * 700];
  const lk = st.tread_lines[Math.min(8, st.tread_lines.length - 1)];  // a few steps up the first flight
  return { at, look: [(lk[0][0] + lk[1][0]) / 2, (lk[0][1] + lk[1][1]) / 2] };
}

/** Parts of rectangle a outside rectangle b (both axis-aligned), as strips; slivers under 100 mm are dropped. */
export function rectMinus(a: Rect, b: Rect): Rect[] {
  const [ax0, ay0, ax1, ay1] = a, [bx0, by0, bx1, by1] = b;
  if (bx1 <= ax0 || bx0 >= ax1 || by1 <= ay0 || by0 >= ay1) return [a];
  const out: Rect[] = [];
  if (by0 > ay0) out.push([ax0, ay0, ax1, by0]);
  if (by1 < ay1) out.push([ax0, by1, ax1, ay1]);
  const y0 = Math.max(ay0, by0), y1 = Math.min(ay1, by1);
  if (bx0 > ax0) out.push([ax0, y0, bx0, y1]);
  if (bx1 < ax1) out.push([bx1, y0, ax1, y1]);
  return out.filter(([x0, y0_, x1, y1_]) => x1 - x0 > 100 && y1_ - y0_ > 100);
}

/** Closed ring of a wall piece along a line from `a` in direction `d`, from t0 to t1, half thickness `h`. */
function rectAlong(a: XY, d: XY, t0: number, t1: number, h: number): XY[] {
  const n: XY = [-d[1], d[0]];
  const p = (t: number, s: number): XY => [a[0] + d[0] * t + n[0] * s, a[1] + d[1] * t + n[1] * s];
  return [p(t0, -h), p(t1, -h), p(t1, h), p(t0, h), p(t0, -h)];
}

function rectRing([x0, y0, x1, y1]: Rect): XY[] {
  return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]];
}

type Side = "S" | "N" | "W" | "E";
const OUT: Record<Side, XY> = { S: [0, -1], N: [0, 1], W: [-1, 0], E: [1, 0] };

/** Steps from the yard up to the plinth on the open side of the sit-out facing the road (or, without a sit-out, at the main door). */
export function entranceSteps(fd: Derived["floors"][number], plinth: number, roadSide: string): Box[] {
  const n = Math.round(plinth / 150);
  if (n < 2) return [];
  const rise = plinth / n, TREAD = 300;
  const road = OUT[(roadSide as Side)] ?? OUT.S;
  const sitout = new Set(fd.rooms.filter((r) => r.type === "sitout").map((r) => r.id));
  const centre = (id: string): XY => { const r = fd.rooms.find((x) => x.id === id)!; const [a, b, c, d] = bbox(r.polygon); return [(a + c) / 2, (b + d) / 2]; };
  type Run = { a: XY; b: XY; out: XY; face: number };
  const runs: Run[] = [];
  for (const e of fd.open_edges) {
    const rid = e.rooms.find((id) => sitout.has(id));
    if (!rid) continue;
    const d = dirOf(e.a, e.b), c = centre(rid);
    let out: XY = [-d[1], d[0]];
    if ((e.a[0] - c[0]) * out[0] + (e.a[1] - c[1]) * out[1] < 0) out = [-out[0], -out[1]];
    if (Math.hypot(e.b[0] - e.a[0], e.b[1] - e.a[1]) >= 900) runs.push({ a: add(e.a, d, 115), b: add(e.b, d, -115), out, face: 115 });
  }
  let pick = runs.filter((r) => r.out[0] * road[0] + r.out[1] * road[1] > 0.7);
  if (!pick.length && runs.length) pick = [runs.reduce((p, q) => (Math.hypot(q.b[0] - q.a[0], q.b[1] - q.a[1]) > Math.hypot(p.b[0] - p.a[0], p.b[1] - p.a[1]) ? q : p))];
  if (!pick.length) {
    const main = fd.openings.find((o) => o.kind === "door" && !o.other_room && o.inward && o.start && o.end && o.valid
      && ["living", "dining", "passage"].includes(fd.rooms.find((r) => r.id === o.room_id)?.type ?? ""));
    if (main) {
      const d = dirOf(main.start!, main.end!);
      pick = [{ a: add(main.start!, d, -150), b: add(main.end!, d, 150), out: [-main.inward![0], -main.inward![1]], face: (main.thickness ?? 230) / 2 }];
    }
  }
  const out: Box[] = [];
  for (const r of pick) {
    for (let k = 1; k < n; k++) {
      const L = (n - k) * TREAD;
      out.push({ kind: "step", a: add(r.a, r.out, r.face + L / 2), b: add(r.b, r.out, r.face + L / 2), thickness: L, z0: 0, z1: k * rise, floor: 0 });
    }
  }
  return out;
}

/** Furniture the user can place, by catalogue kind: the 3D model, footprint (w along its front, d deep), height, colour. */
export const FURNITURE = {
  bed_double: { model: "bedDouble", w: 1500, d: 2050, h: 650, color: "#7a5230" },
  bed_single: { model: "bedSingle", w: 1000, d: 2050, h: 650, color: "#7a5230" },
  wardrobe: { model: "bookcaseClosedDoors", w: 1200, d: 600, h: 2100, color: "#8a6a4a" },
  bedside_table: { model: "cabinetBedDrawerTable", w: 450, d: 400, h: 550, color: "#7a5230" },
  sofa: { model: "loungeSofa", w: 2100, d: 850, h: 850, color: "#5a6e7a" },
  armchair: { model: "loungeChair", w: 850, d: 850, h: 800, color: "#6b7b86" },
  coffee_table: { model: "tableCoffee", w: 1000, d: 500, h: 400, color: "#7a5230" },
  tv_unit: { model: "cabinetTelevision", w: 1500, d: 400, h: 500, color: "#3d3a36" },
  dining_table: { model: "table", w: 1500, d: 900, h: 760, color: "#7a5230" },
  chair: { model: "chair", w: 450, d: 450, h: 900, color: "#8a6a4a" },
  desk: { model: "desk", w: 1200, d: 600, h: 750, color: "#7a5230" },
  study_chair: { model: "chairDesk", w: 500, d: 500, h: 900, color: "#3d3a36" },
  bookshelf: { model: "bookcaseOpen", w: 1000, d: 350, h: 1800, color: "#8a6a4a" },
  plant: { model: "pottedPlant", w: 400, d: 400, h: 1000, color: "#4f7a3a" },
  rug: { model: "rugRectangle", w: 2000, d: 1400, h: 8, color: "#b9a58c" },
  bench: { model: "bench", w: 1200, d: 400, h: 450, color: "#7a5230" },
  fridge: { model: "kitchenFridgeLarge", w: 700, d: 700, h: 1800, color: "#dfe3e6" },
  washing_machine: { model: "washer", w: 600, d: 600, h: 850, color: "#eef0f2" },
} as const;
export type FurnitureKind = keyof typeof FURNITURE;
export type PlacedItem = NonNullable<Derived["floors"][number]["furniture"]>[number];

/** True when the user placed any furniture in this room: it then gets none automatically. */
export const hasPlaced = (r: DerivedRoom, items: PlacedItem[] = []) =>
  items.some((f) => r.clear_rings.some((rs) => rs[0] && inRing(f.position, rs[0])));

/** The furniture the user placed on a floor: a model anchor (plus a plain stand-in while the models load) per item. */
export function placedFurniture(items: PlacedItem[] = [], z0: number, floor: number): Box[] {
  return items.flatMap((f) => {
    const c = FURNITURE[f.kind];
    if (!c) return [];
    const t = (f.rotation_deg * Math.PI) / 180, d: XY = [Math.cos(t), Math.sin(t)], face: XY = [Math.sin(t), -Math.cos(t)];
    const box = (w: number, depth: number, za: number, zb: number, color: string): Box => ({ kind: "furniture",
      a: add(f.position, d, -w / 2), b: add(f.position, d, w / 2), thickness: depth, z0: z0 + za, z1: z0 + zb, floor, color, face });
    const out: Box[] = [{ ...box(c.w, c.d, 0, c.h, c.color), model: c.model, color: undefined }, { ...box(c.w, c.d, 0, c.h, c.color), part: true }];
    if (f.kind === "tv_unit") out.push({ ...box(1100, 150, 500, 1150, "#111418"), model: "televisionModern", color: undefined });
    return out;
  });
}

/** Typical furniture, fittings and a ceiling light for a room.
 * Each item is an anchor box naming a 3D model (public/models, Kenney CC0; "car" is drawn in code) and the way its front
 * faces; the plain boxes marked `part` draw the same item while the models load. An item is only placed where it fits
 * inside the room's real outline (L-shaped rooms) and stays out of the space in front of every door; otherwise the
 * next wall / position is tried. */
export function furnish(r: Derived["floors"][number]["rooms"][number], openings: Derived["floors"][number]["openings"], z0: number, wallH: number, floor: number,
  openEdges: Derived["floors"][number]["open_edges"] = [], roadSide: Side = "S"): Box[] {
  const ring = r.clear_rings[0]?.[0];
  if (!ring || ring.length < 4) return [];
  const [x0, y0, x1, y1] = bbox(ring);
  const W = x1 - x0, D = y1 - y0, cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
  const out: Box[] = [];
  const sideLen = (s: Side) => (s === "S" || s === "N" ? W : D);
  // doors (and, less important, windows) on each side of this room, and the space kept free in front of each door
  const score: Record<Side, number> = { S: 0, N: 0, W: 0, E: 0 };
  const keepClear: [number, number, number, number][] = [];
  for (const o of openings) {
    if (!o.start || !o.end || (o.room_id !== r.id && o.other_room !== r.id)) continue;
    const m: XY = [(o.start[0] + o.end[0]) / 2, (o.start[1] + o.end[1]) / 2];
    const dist: Record<Side, number> = { S: Math.abs(m[1] - y0), N: Math.abs(m[1] - y1), W: Math.abs(m[0] - x0), E: Math.abs(m[0] - x1) };
    const s = (Object.keys(dist) as Side[]).reduce((p, q) => (dist[q] < dist[p] ? q : p));
    const door = o.kind === "door" || o.kind === "opening";
    if (dist[s] < 400) score[s] += door ? 10 : 1;
    if (door) {
      const d = dirOf(o.start, o.end);
      let n: XY = [-d[1], d[0]];
      if ((cx - m[0]) * n[0] + (cy - m[1]) * n[1] < 0) n = [-n[0], -n[1]];  // into this room
      const depth = Math.max(o.width, 800) + 150;
      const pts = [add(o.start, d, -100), add(o.end, d, 100)].flatMap((p) => [p, add(p, n, depth)]);
      keepClear.push([Math.min(...pts.map((p) => p[0])), Math.min(...pts.map((p) => p[1])), Math.max(...pts.map((p) => p[0])), Math.max(...pts.map((p) => p[1]))]);
    }
  }
  // open (unwalled) sides, e.g. the front of a sit-out with its steps: nothing against them, and a clear band behind them
  for (const e of r.type === "car_porch" ? [] : openEdges) {  // a car porch's open side is where the car drives in
    if (!e.rooms.includes(r.id)) continue;
    const m: XY = [(e.a[0] + e.b[0]) / 2, (e.a[1] + e.b[1]) / 2];
    const dist: Record<Side, number> = { S: Math.abs(m[1] - y0), N: Math.abs(m[1] - y1), W: Math.abs(m[0] - x0), E: Math.abs(m[0] - x1) };
    const s = (Object.keys(dist) as Side[]).reduce((p, q) => (dist[q] < dist[p] ? q : p));
    score[s] += 100;
    const band = 1200;
    keepClear.push(s === "S" ? [x0, y0, x1, y0 + band] : s === "N" ? [x0, y1 - band, x1, y1] : s === "W" ? [x0, y0, x0 + band, y1] : [x1 - band, y0, x1, y1]);
  }
  const sides = (Object.keys(score) as Side[]).filter((q) => score[q] < 100).sort((p, q) => score[p] - score[q] || sideLen(q) - sideLen(p));
  if (!sides.length) return [];
  const turn = (r.furniture_turn ?? 0) % sides.length;  // the user turned the furniture on to the next wall(s)
  sides.push(...sides.splice(0, turn));
  const best = sides[0];
  const opposite: Record<Side, Side> = { S: "N", N: "S", W: "E", E: "W" };
  const IN: Record<Side, XY> = { S: [0, 1], N: [0, -1], W: [1, 0], E: [-1, 0] };
  /** Box of width w (along the wall) and depth d against side s, `gap` off the wall, centred at fraction `at` along it; faces into the room. */
  const against = (s: Side, w: number, d: number, za: number, zb: number, color: string, gap = 0, at = 0.5): Box => {
    const L = sideLen(s), c = Math.min(Math.max(at * L, w / 2), L - w / 2);
    const off = gap + d / 2;
    const [a, b]: [XY, XY] = s === "S" ? [[x0 + c - w / 2, y0 + off], [x0 + c + w / 2, y0 + off]]
      : s === "N" ? [[x0 + c - w / 2, y1 - off], [x0 + c + w / 2, y1 - off]]
      : s === "W" ? [[x0 + off, y0 + c - w / 2], [x0 + off, y0 + c + w / 2]]
      : [[x1 - off, y0 + c - w / 2], [x1 - off, y0 + c + w / 2]];
    return { kind: "furniture", a, b, thickness: d, z0: z0 + za, z1: z0 + zb, floor, color, face: IN[s] };
  };
  const corners = (b: Box): XY[] => {
    const d = dirOf(b.a, b.b), n: XY = [-d[1], d[0]], h = b.thickness / 2 - 1;
    const a = add(b.a, d, 1), e = add(b.b, d, -1);
    return [add(a, n, h), add(a, n, -h), add(e, n, h), add(e, n, -h)];
  };
  const taken: [number, number, number, number][] = [];
  const box2 = (b: Box): [number, number, number, number] => { const c = corners(b); return [Math.min(...c.map((p) => p[0])), Math.min(...c.map((p) => p[1])), Math.max(...c.map((p) => p[0])), Math.max(...c.map((p) => p[1]))]; };
  const hits = (p: number[], q: number[]) => Math.min(p[2], q[2]) - Math.max(p[0], q[0]) > 30 && Math.min(p[3], q[3]) - Math.max(p[1], q[1]) > 30;
  /** One item: the model anchor plus the fallback boxes, only if it fits, leaves door space free and does not overlap other furniture. */
  const put = (model: string, anchor: Box, parts: Box[] = [anchor], face?: XY, overlapOk = false): boolean => {
    if (!corners(anchor).every((p) => inRing(p, ring))) return false;
    const bb = box2(anchor);
    if (anchor.z0 < z0 + 1500 && (keepClear.some((k) => hits(bb, k)) || (!overlapOk && taken.some((k) => hits(bb, k))))) return false;
    if (anchor.z0 < z0 + 1500) taken.push(bb);
    out.push({ ...anchor, model, face: face ?? anchor.face, color: undefined }, ...parts.map((p) => ({ ...p, part: true })));
    return true;
  };
  /** Try walls (in order) and positions along them until the item fits. */
  const place = (model: string, walls: Side[], ats: number[], make: (s: Side, at: number) => { anchor: Box; parts?: Box[]; face?: XY }) => {
    for (const s of walls) for (const at of ats) {
      const m = make(s, at);
      if (put(model, m.anchor, m.parts, m.face)) return { s, at };
    }
    return null;
  };
  /** A small light fixed on wall s at `at` along it, its bottom `za` above the floor; left out over a door or window. */
  const sconce = (s: Side, at: number, za: number) => {
    if (at <= 0.03 || at >= 0.97) return;
    // a dark wall plate with a small shade in front of it, the shade glowing at dusk
    const plate: Box = { ...against(s, 170, 25, za - 25, za + 185, "#2f2c29", 0, at), kind: "light", wallLight: true };
    const shade: Box = { ...against(s, 120, 85, za, za + 150, "#fff1d6", 25, at), kind: "light", wallLight: true };
    const m: XY = [(plate.a[0] + plate.b[0]) / 2, (plate.a[1] + plate.b[1]) / 2];
    const near = (o: Derived["floors"][number]["openings"][number]) => {
      if (!o.start || !o.end || (o.room_id !== r.id && o.other_room !== r.id)) return false;
      const d = dirOf(o.start, o.end), L = Math.hypot(o.end[0] - o.start[0], o.end[1] - o.start[1]);
      const tt = Math.min(Math.max((m[0] - o.start[0]) * d[0] + (m[1] - o.start[1]) * d[1], 0), L);
      return Math.hypot(m[0] - (o.start[0] + d[0] * tt), m[1] - (o.start[1] + d[1] * tt)) < 450;
    };
    if (inRing(m, ring) && !openings.some(near)) out.push(plate, shade);
  };
  const WOOD = "#7a5230", DARK = "#3d3a36", WHITE = "#f4f2ee";
  const t = r.type;
  if (t === "bedroom" && W >= 2400 && D >= 2400) {
    const bed = place(Math.max(W, D) >= 2700 ? "bedDouble" : "bedSingle", sides, [0.5, 0.35, 0.65], (s, at) => {
      const bw = sideLen(s) >= 2700 ? 1500 : 1000;
      return { anchor: against(s, bw, 2050, 0, 650, WOOD, 0, at), parts: [against(s, bw + 100, 80, 0, 1000, WOOD, 0, at),
        against(s, bw, 2000, 0, 420, WOOD, 80, at), against(s, bw - 60, 1900, 420, 560, "#ece6da", 120, at), against(s, bw - 300, 400, 560, 650, WHITE, 180, at)] };
    });
    if (bed) {
      const L = sideLen(bed.s), bw = L >= 2700 ? 1500 : 1000, c = Math.min(Math.max(bed.at * L, bw / 2), L - bw / 2);
      place("cabinetBedDrawerTable", [bed.s], [(c + bw / 2 + 280) / L, (c - bw / 2 - 280) / L], (s, at) => ({ anchor: against(s, 450, 400, 0, 550, WOOD, 0, at) }));
      for (const x of [c - bw / 2 - 280, c + bw / 2 + 280]) sconce(bed.s, x / L, 1250);  // reading lights over the bedside tables
    }
    place("bookcaseClosedDoors", sides.filter((q) => q !== bed?.s), [0.15, 0.85, 0.5], (s, at) => ({ anchor: against(s, 1200, 600, 0, 2100, "#8a6a4a", 0, at) }));
  } else if (t === "living" && W >= 2700 && D >= 2700) {
    const sofa = place("loungeSofa", sides, [0.5, 0.4, 0.6], (s, at) => {
      const sw = Math.min(2100, sideLen(s) - 600);
      return { anchor: against(s, sw, 850, 0, 850, "#5a6e7a", 0, at), parts: [against(s, sw, 850, 0, 450, "#5a6e7a", 0, at), against(s, sw, 200, 450, 850, "#5a6e7a", 0, at)] };
    });
    if (sofa) {
      place("tableCoffee", [sofa.s], [sofa.at], (s, at) => ({ anchor: against(s, 1000, 500, 0, 400, WOOD, 1250, at) }));
      const o = opposite[sofa.s];
      const tv = place("cabinetTelevision", [o], [0.5, 0.35, 0.65], (s, at) => ({ anchor: against(s, 1500, 400, 0, 500, DARK, 0, at) }));
      if (tv) put("televisionModern", against(o, 1100, 150, 500, 1150, "#111418", 125, tv.at), undefined, undefined, true);
      if (tv) for (const k of [-1, 1]) sconce(o, tv.at + (k * 1050) / sideLen(o), 1950);  // a wall light each side of the TV
      place("loungeChair", sides.filter((q) => q !== sofa.s && q !== o), [0.3, 0.7], (s, at) => ({ anchor: against(s, 850, 850, 0, 800, "#6b7b86", 150, at) }));
      place("pottedPlant", [sofa.s, ...sides], [0.03, 0.97], (s, at) => ({ anchor: against(s, 400, 400, 0, 1000, "#4f7a3a", 50, at) }));
      put("rugRectangle", against(sofa.s, Math.min(2200, sideLen(sofa.s) - 800), 1500, 0, 8, "#b9a58c", 900, sofa.at), undefined, undefined, true);
    }
  } else if (t === "dining" && W >= 2600 && D >= 2600) {
    const long = W >= D;
    const tw = 1500, td = 900;
    const [a, b]: [XY, XY] = long ? [[cx - tw / 2, cy], [cx + tw / 2, cy]] : [[cx, cy - tw / 2], [cx, cy + tw / 2]];
    const legs: Box[] = [{ kind: "furniture", a, b, thickness: td, z0: z0 + 720, z1: z0 + 760, floor, color: WOOD }];
    for (const k of [-0.35, 0.35]) for (const j of [-0.42, 0.42]) {
      const p: XY = long ? [cx + k * tw, cy + j * td] : [cx + j * td, cy + k * tw];
      legs.push({ kind: "furniture", a: p, b: p, thickness: 60, z0, z1: z0 + 720, floor, color: WOOD, round: true });
    }
    if (put("table", { kind: "furniture", a, b, thickness: td, z0, z1: z0 + 760, floor, face: long ? [0, 1] : [1, 0] }, legs)) {
      for (const k of [-0.3, 0, 0.3]) for (const j of [-1, 1]) {  // up to six chairs facing the table
        const p: XY = long ? [cx + k * tw, cy + j * (td / 2 + 250)] : [cx + j * (td / 2 + 250), cy + k * tw];
        const q: XY = long ? [p[0], p[1] + j * 200] : [p[0] + j * 200, p[1]];
        const seat: Box = { kind: "furniture", a: long ? [p[0] - 225, p[1]] : [p[0], p[1] - 225], b: long ? [p[0] + 225, p[1]] : [p[0], p[1] + 225], thickness: 450, z0, z1: z0 + 900, floor };
        put("chair", seat, [{ ...seat, z1: z0 + 450, color: "#8a6a4a" },
          { kind: "furniture", a: long ? [q[0] - 210, q[1]] : [q[0], q[1] - 210], b: long ? [q[0] + 210, q[1]] : [q[0], q[1] + 210], thickness: 40, z0: z0 + 450, z1: z0 + 900, floor, color: "#8a6a4a" }],
          long ? [0, -j] : [-j, 0]);
      }
    }
  } else if (t === "kitchen" && Math.min(W, D) >= 1800) {
    const run = (s: Side, len: number, startAt: number, withAppliances: boolean) => {  // a counter of ~600 mm units; units in front of a door are left out
      const n = Math.max(1, Math.floor(len / 600)), u = len / n, L = sideLen(s);
      for (let k = 0; k < n; k++) {
        const model = withAppliances && k === Math.floor(n / 2) ? "kitchenSink" : withAppliances && k === n - 1 && n > 2 ? "kitchenStove" : "kitchenCabinet";
        const at = (startAt + (k + 0.5) * u) / L;
        put(model, against(s, u, 600, 0, 890, "#e9e4da", 0, at), [against(s, u, 600, 0, 850, "#e9e4da", 0, at), against(s, u, 620, 850, 890, "#3b3b3b", 0, at)]);
      }
    };
    run(best, sideLen(best) - 50, 25, true);
    const s2 = sides.find((q) => q !== best && q !== opposite[best] && score[q] < 10);
    if (s2 && Math.min(W, D) >= 2400) {
      const l2 = sideLen(s2) - 700;
      run(s2, l2, best === "S" || best === "W" ? 650 : sideLen(s2) - 650 - l2, false);  // the L starts at the corner it shares with the first counter
    }
    if (Math.min(W, D) >= 2400) place("kitchenFridgeLarge", [opposite[best], ...sides], [0.1, 0.9], (s, at) => ({ anchor: against(s, 700, 700, 0, 1750, "#d9dde0", 0, at) }));
  } else if (t === "bath" && Math.min(W, D) >= 1100) {
    place("toilet", sides, [0.75, 0.25, 0.5], (s, at) => ({ anchor: against(s, 450, 700, 0, 800, WHITE, 0, at),
      parts: [against(s, 400, 650, 0, 400, WHITE, 0, at), against(s, 450, 180, 400, 800, WHITE, 0, at)] }));
    place("bathroomSink", sides, [0.2, 0.8, 0.5], (s, at) => ({ anchor: against(s, 500, 450, 0, 880, WHITE, 0, at), parts: [against(s, 500, 420, 780, 880, WHITE, 0, at)] }));
    if (Math.min(W, D) >= 1400 && Math.max(W, D) >= 1900) place("shower", sides, [0.85, 0.15], (s, at) => ({ anchor: against(s, 900, 900, 0, 2000, "#dfe6ea", 0, at) }));
  } else if (t === "work_area" && Math.min(W, D) >= 1200) {
    place("washer", sides, [0.2, 0.8, 0.5], (s, at) => ({ anchor: against(s, 600, 600, 0, 850, "#e6e8ea", 0, at) }));
    place("kitchenSink", sides, [0.75, 0.25, 0.5], (s, at) => ({ anchor: against(s, 900, 550, 0, 850, "#b9c0c4", 0, at), parts: [against(s, 900, 550, 650, 850, "#b9c0c4", 0, at)] }));
  } else if (t === "sitout" && Math.min(W, D) >= 1500) {  // a wooden bench along the wall and a potted plant, as on most Kerala sit-outs
    place("bench", sides, [0.5, 0.3, 0.7], (s, at) => {
      const bl = Math.min(1600, sideLen(s) - 500);
      return { anchor: against(s, bl, 450, 0, 450, WOOD, 80, at), parts: [against(s, bl, 450, 400, 450, WOOD, 80, at)] };
    });
    place("pottedPlant", sides, [0.04, 0.96], (s, at) => ({ anchor: against(s, 450, 450, 0, 1100, "#4f7a3a", 60, at) }));
    const houseWall = (Object.keys(score) as Side[]).filter((q) => score[q] >= 10 && score[q] < 100).sort((p, q) => score[q] - score[p])[0];
    if (houseWall) for (const at of [0.15, 0.85]) sconce(houseWall, at, 2000);
  } else if (t === "car_porch" && Math.min(W, D) >= 2400) {
    const long = W >= D;
    const L = Math.min(4400, Math.max(W, D) - 400), Wd = 1800;
    const box = (along0: number, along1: number, w: number, za: number, zb: number, color: string, off = 0): Box => {
      const [a, b]: [XY, XY] = long ? [[cx + along0, cy + off], [cx + along1, cy + off]] : [[cx + off, cy + along0], [cx + off, cy + along1]];
      return { kind: "car", a, b, thickness: w, z0: z0 + za, z1: z0 + zb, floor, color };
    };
    const parts = [box(-L / 2, L / 2, Wd - 100, 250, 850, "#b9bec4"), box(-L * 0.28, L * 0.25, Wd - 250, 850, 1400, "#2b3640")];
    // the anchor runs across the car (a to b = width) so the car's length follows the porch
    const [a, b]: [XY, XY] = long ? [[cx, cy - Wd / 2], [cx, cy + Wd / 2]] : [[cx - Wd / 2, cy], [cx + Wd / 2, cy]];
    // nose towards the road when the porch runs that way (parked to drive out forwards); else along the porch
    const axis: XY = long ? [1, 0] : [0, 1], rd = OUT[roadSide] ?? OUT.S;
    const face: XY = Math.abs(rd[0] * axis[0] + rd[1] * axis[1]) > 0.5 ? rd : axis;
    // the car model (public/models/car.glb, the owner's download); without that file the app draws its own car
    put("car", { kind: "car", a, b, thickness: L, z0, z1: z0 + 1450, floor, face }, parts);
  } else if (t === "study" && Math.min(W, D) >= 2000) {
    const desk = place("desk", sides, [0.5, 0.3, 0.7], (s, at) => ({ anchor: against(s, 1200, 600, 0, 760, WOOD, 0, at),
      parts: [against(s, 1200, 600, 720, 760, WOOD, 0, at), against(s, 1100, 550, 0, 720, "#6b4a2f", 25, at)] }));
    if (desk) {
      const ch = against(desk.s, 450, 450, 0, 900, DARK, 650, desk.at);
      put("chairDesk", ch, [{ ...ch, z1: z0 + 450 }], [-IN[desk.s][0], -IN[desk.s][1]]);
    }
  } else if (t === "prayer") {
    out.push(against(best, 600, 400, 0, 750, WOOD), { kind: "furniture", a: [cx, cy], b: [cx, cy], thickness: 160, z0, z1: z0 + 600, floor, color: "#c8a03a", round: true });
  } else if (t === "store" && Math.min(W, D) >= 1200) {
    place("bookcaseOpen", sides, [0.5], (s, at) => ({ anchor: against(s, Math.min(1500, sideLen(s) - 200), 400, 0, 1800, "#9a8f80", 0, at) }));
  }
  if (["living", "dining", "bedroom"].includes(t) && Math.min(W, D) >= 2400) {  // ceiling fan
    put("ceilingFan", { kind: "fan", a: [cx - 600, cy], b: [cx + 600, cy], thickness: 1200, z0: z0 + wallH - 500, z1: z0 + wallH, floor, face: [0, 1] }, [
      { kind: "fan", a: [cx, cy], b: [cx, cy], thickness: 160, z0: z0 + wallH - 450, z1: z0 + wallH, floor, color: "#f0ede6", round: true },
      { kind: "fan", a: [cx - 600, cy], b: [cx + 600, cy], thickness: 110, z0: z0 + wallH - 470, z1: z0 + wallH - 450, floor, color: "#f0ede6" },
      { kind: "fan", a: [cx, cy - 600], b: [cx, cy + 600], thickness: 110, z0: z0 + wallH - 470, z1: z0 + wallH - 450, floor, color: "#f0ede6" }]);
  }
  if (t !== "car_porch" && t !== "staircase") {
    const p: XY = ["living", "dining", "bedroom"].includes(t) && Math.min(W, D) >= 2400 ? [cx + Math.min(W / 4, 900), cy] : [cx, cy];
    out.push({ kind: "light", a: p, b: p, thickness: 280, z0: z0 + wallH - 40, z1: z0 + wallH - 5, floor, color: "#fff6dc", round: true });
  }
  return out;
}

/** A room's own wall paint: a thin coat on the inside faces of its walls, left open where its doors and windows are
 *  (and only under / over a window). */
export function paintCoat(r: Derived["floors"][number]["rooms"][number], openings: Derived["floors"][number]["openings"], z0: number, wallH: number,
  floor: number): Box[] {
  const ring = r.clear_rings[0]?.[0];
  if (!ring || !r.wall_colour) return [];
  const out: Box[] = [];
  for (let k = 0; k < ring.length; k++) {
    const a = ring[k], b = ring[(k + 1) % ring.length];
    const L = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (L < 100) continue;
    const d = dirOf(a, b);
    let n: XY = [-d[1], d[0]];  // into the room
    if (!inRing([(a[0] + b[0]) / 2 + n[0] * 50, (a[1] + b[1]) / 2 + n[1] * 50], ring)) n = [-n[0], -n[1]];
    const gaps: [number, number, number, number][] = [];  // along-from, along-to, sill, head of the openings on this wall
    for (const o of openings) {
      if (!o.start || !o.end || (o.room_id !== r.id && o.other_room !== r.id)) continue;
      const m: XY = [(o.start[0] + o.end[0]) / 2, (o.start[1] + o.end[1]) / 2];
      const off = (m[0] - a[0]) * n[0] + (m[1] - a[1]) * n[1], along = (m[0] - a[0]) * d[0] + (m[1] - a[1]) * d[1];
      if (Math.abs(off) > (o.thickness ?? 230) / 2 + 150 || along < -50 || along > L + 50) continue;
      const ta = (o.start[0] - a[0]) * d[0] + (o.start[1] - a[1]) * d[1], tb = (o.end[0] - a[0]) * d[0] + (o.end[1] - a[1]) * d[1];
      gaps.push([Math.min(ta, tb), Math.max(ta, tb), o.sill_height, o.sill_height + o.height]);
    }
    const coat = (t0: number, t1: number, za: number, zb: number) => {
      if (t1 - t0 > 20 && zb - za > 20) out.push({ kind: "paint", a: add(add(a, d, t0), n, 6), b: add(add(a, d, t1), n, 6), thickness: 10, z0: z0 + za, z1: z0 + zb, floor, color: r.wall_colour ?? undefined });
    };
    let t = 0;
    for (const [g0, g1, sill, head] of gaps.sort((p, q) => p[0] - q[0])) {
      coat(t, Math.max(t, g0), 0, wallH);
      coat(Math.max(t, g0), Math.min(g1, L), 0, sill);  // under a window
      coat(Math.max(t, g0), Math.min(g1, L), Math.min(head, wallH), wallH);  // over a door or window
      t = Math.max(t, g1);
    }
    coat(t, L, 0, wallH);
  }
  return out;
}

/** Whether segment [ax, ay, bx, by] touches the rectangle x0..x1, y0..y1 (Liang-Barsky clipping). */
export function segHitsRect([ax, ay, bx, by]: number[], x0: number, y0: number, x1: number, y1: number): boolean {
  let t0 = 0, t1 = 1;
  const dx = bx - ax, dy = by - ay;
  for (const [p, q] of [[-dx, ax - x0], [dx, x1 - ax], [-dy, ay - y0], [dy, y1 - ay]]) {
    if (p === 0) { if (q < 0) return false; continue; }
    const r = q / p;
    if (p < 0) { if (r > t1) return false; t0 = Math.max(t0, r); } else { if (r < t0) return false; t1 = Math.min(t1, r); }
  }
  return true;
}

export function inRing(p: XY, ring: XY[]): boolean {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j];
    if ((yi > p[1]) !== (yj > p[1]) && p[0] < ((xj - xi) * (p[1] - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

/** Inward offset of an axis-aligned-ish ring by d (approximate, for parapet thickness). */
function shrink(ring: XY[], d: number): XY[] {
  const pts = ring.slice(0, -1);
  const n = pts.length;
  let area = 0;
  for (let i = 0; i < n; i++) { const [x1, y1] = pts[i]; const [x2, y2] = pts[(i + 1) % n]; area += x1 * y2 - x2 * y1; }
  const s = area > 0 ? 1 : -1;
  const out: XY[] = pts.map((p, i) => {
    const prev = pts[(i - 1 + n) % n], next = pts[(i + 1) % n];
    const e1 = norm([p[0] - prev[0], p[1] - prev[1]]), e2 = norm([next[0] - p[0], next[1] - p[1]]);
    const n1: XY = [-e1[1] * s, e1[0] * s], n2: XY = [-e2[1] * s, e2[0] * s];
    const bis = norm([n1[0] + n2[0], n1[1] + n2[1]]);
    const cos = bis[0] * n1[0] + bis[1] * n1[1] || 1;
    return [p[0] + (bis[0] * d) / cos, p[1] + (bis[1] * d) / cos];
  });
  return [...out, out[0]];
}

function norm(v: XY): XY {
  const l = Math.hypot(v[0], v[1]) || 1;
  return [v[0] / l, v[1] / l];
}

/** Order-independent signature of wall outlines, used to check that the 3D view shows the saved 2D walls. */
export function wallSignature(ringsList: XY[][][]): number {
  let sum = 0;
  for (const rings of ringsList) for (const ring of rings) for (const [x, y] of ring) sum += Math.round(x) + 2 * Math.round(y);
  return sum;
}

/** Ground level (mm, road side = 0) at p on a plot sloping evenly to `back` at the far side (same rule as the backend's ground_level). */
export function groundLevel(plot: XY[], road: Side, back: number, p: XY): number {
  const xs = plot.map((q) => q[0]), ys = plot.map((q) => q[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const t = road === "N" ? (y1 - p[1]) / (y1 - y0 || 1) : road === "W" ? (p[0] - x0) / (x1 - x0 || 1) : road === "E" ? (x1 - p[0]) / (x1 - x0 || 1) : (p[1] - y0) / (y1 - y0 || 1);
  return back * Math.min(Math.max(t, 0), 1);
}

/** Direction towards the sun as (sheet x, sheet y, up), unit length, for a plot at `lat` degrees, the 15th of `month`
 * (1-12) at `hour` of local sun time (12 = sun highest), with true north `north` degrees clockwise from sheet up.
 * shortcut: textbook declination formula (about 1 degree out), sun time not clock time; fine for seeing which side gets sun. */
export function sunDir(lat: number, month: number, hour: number, north: number): [number, number, number] {
  const r = Math.PI / 180, day = [15, 46, 74, 105, 135, 166, 196, 227, 258, 288, 319, 349][month - 1];
  const d = 23.44 * r * Math.sin((2 * Math.PI * (284 + day)) / 365), h = 15 * (hour - 12) * r, p = lat * r, a = north * r;
  const e = -Math.cos(d) * Math.sin(h), n = Math.cos(p) * Math.sin(d) - Math.sin(p) * Math.cos(d) * Math.cos(h);
  const up = Math.sin(p) * Math.sin(d) + Math.cos(p) * Math.cos(d) * Math.cos(h);
  return [e * Math.cos(a) + n * Math.sin(a), -e * Math.sin(a) + n * Math.cos(a), up];
}
