import { describe, expect, it } from "vitest";
import { buildHouse, inRing, paintCoat, segHitsRect } from "./house3d";
import type { Derived, Model } from "./types";

// minimal one-room model: 4 x 3 m room with one window and one door
function fixture(widthMm: number): { model: Model; derived: Derived } {
  const x1 = 1000 + widthMm;
  const ring: [number, number][] = [[885, 885], [x1 + 115, 885], [x1 + 115, 4115], [885, 4115], [885, 885]];
  const hole: [number, number][] = [[1115, 1115], [x1 - 115, 1115], [x1 - 115, 3885], [1115, 3885], [1115, 1115]];
  const model = {
    building: { plinth_height: 450, walls: { exterior_thickness: 230, interior_thickness: 115, height: 3000 },
      floors: [{ id: "F", name: "Ground", level: 0, elevation: 0, floor_height: 3000, rooms: [], openings: [], dimensions: [], annotations: [], columns: [] }],
      roof: { kind: "flat", pitch_deg: 25, overhang: 600, parapet: 900, slab_thickness: null } },
  } as unknown as Model;
  const derived = {
    floors: [{
      floor_id: "F", name: "Ground", level: 0, walls: [], wall_rings: [[ring, hole]], open_edges: [], rooms: [], dimensions: [], annotations: [],
      footprint_rings: [[ring]], areas: { enclosed_builtup: 0, covered_open: 0, total_builtup: 0, carpet: 0 },
      openings: [
        { id: "W", kind: "window", tag: "W1", room_id: "R", width: 1200, height: 1200, sill_height: 900, start: [1500, 1000], end: [2700, 1000], thickness: 230, valid: true, issues: [] },
        { id: "D", kind: "door", tag: "D1", room_id: "R", width: 900, height: 2100, sill_height: 0, start: [1000, 2000], end: [1000, 2900], thickness: 230, valid: true, issues: [],
          door: { hinge: [1115, 2000], closed: [1115, 2900], leaf_end: [2015, 2000], radius: 900, start_angle: 90, end_angle: 0 } },
      ],
    }],
    site: { roads: [], access_points: [], boundary_source: "user_entered" }, plot: { boundary: [], area: 0, setbacks_measured: {} },
    totals: { builtup: 0, carpet: 0, ground_coverage: 0, far: null, coverage_ratio: null },
  } as unknown as Derived;
  return { model, derived };
}

describe("3D house geometry", () => {
  it("extrudes walls on the plinth to wall height and adds openings", () => {
    const g = buildHouse(...Object.values(fixture(4000)) as [Model, Derived]);
    const wall = g.extrusions.find((e) => e.kind === "wall")!;
    expect(wall.z0).toBe(450);
    expect(wall.z1).toBe(3450);
    expect(g.boxes.filter((b) => b.kind === "glass")).toHaveLength(1);
    expect(g.boxes.find((b) => b.kind === "sill-wall")!.z1).toBe(450 + 900);
    expect(g.boxes.find((b) => b.kind === "lintel" && b.a[0] === 1500)!.z0).toBe(450 + 2100);
    expect(g.boxes.filter((b) => b.kind === "door")).toHaveLength(1);
    expect(g.extrusions.some((e) => e.kind === "parapet")).toBe(true);
  });
  it("follows a change of room width (2D and 3D use the same geometry)", () => {
    const a = buildHouse(...Object.values(fixture(4000)) as [Model, Derived]);
    const b = buildHouse(...Object.values(fixture(4572)) as [Model, Derived]);
    expect(b.bounds[2] - a.bounds[2]).toBeCloseTo(572);
    const wallB = b.extrusions.find((e) => e.kind === "wall")!;
    expect(Math.max(...wallB.rings[0].map((p) => p[0]))).toBe(1000 + 4572 + 115);
  });
  it("builds a pitched roof when requested", () => {
    const f = fixture(4000);
    (f.model.building.roof as { kind: string }).kind = "gable";
    const g = buildHouse(f.model, f.derived);
    expect(g.roof.length).toBeGreaterThan(0);
    expect(Math.max(...g.roof.flatMap((t) => t.pts.map((p) => p[2])))).toBeGreaterThan(g.height);
    // the gable ends are wall on the wall line, not roofing out at the overhang; every roof piece slopes
    const [x0, y0, x1, y1] = g.bounds;
    const gables = g.roof.filter((t) => t.kind === "gable");
    expect(gables.length).toBe(6);
    for (const p of gables.flatMap((t) => t.pts)) expect(p[0] >= x0 - 1 && p[0] <= x1 + 1 && p[1] >= y0 - 1 && p[1] <= y1 + 1).toBe(true);
    for (const t of g.roof.filter((q) => q.kind === "roof")) expect(new Set(t.pts.map((p) => Math.round(p[2]))).size).toBeGreaterThan(1);
    const hip = { ...f.model, building: { ...f.model.building, roof: { ...f.model.building.roof, kind: "hip" } } } as Model;
    expect(buildHouse(hip, f.derived).roof.every((t) => t.kind === "roof")).toBe(true);
  });
  it("adds frames, a sunshade over exterior windows, floor finishes and a compound wall with a gate", () => {
    const f = fixture(4000);
    const o = f.derived.floors[0].openings[0] as { inward?: [number, number] };
    o.inward = [0, 1];
    f.derived.floors[0].rooms = [{ id: "R", name: "Bedroom", type: "bedroom", polygon: [], valid: true, locked: false, clear_area: 0, clear_width: 0,
      clear_depth: 0, clear_rings: [[[[1115, 1115], [4885, 1115], [4885, 3885], [1115, 3885], [1115, 1115]]]], label_pos: [3000, 2500], label: "", area_label: "" }];
    f.derived.plot.boundary = [[0, 0], [8000, 0], [8000, 9000], [0, 9000]];
    f.derived.site.access_points = [{ id: "G", kind: "gate", side: "S", a: [2000, 0], b: [5000, 0], width: 3000 }];
    (f.derived.site as unknown as Record<string, unknown>).works = {
      levels: { ground_mm: 0, road_mm: 0, road_assumed: true, plinth_mm: 450, porch_mm: 150 }, plinth_rings: [],
      parking: { porch_floor_mm: 150, road_level_mm: 0, porch_ids: [], gate: null, driveway: null, issues: [] },
      roof: { kind: "flat", access: "stair", stair_cabin: null, issues: [], downpipes: [[885, 4265], [5115, 4265]],
        tank: { center: [3000, 2500], diameter: 1100, stand: 1200, stand_height: 450, height: 1200, clearance_mm: 800, reachable: true } },
    };
    const g = buildHouse(f.model, f.derived);
    expect(g.boxes.filter((b) => b.kind === "frame").length).toBeGreaterThanOrEqual(4);
    const ch = g.boxes.find((b) => b.kind === "chajja")!;
    expect(ch.a[1]).toBeLessThan(1000);  // projects outwards (away from the room)
    expect(g.extrusions.find((e) => e.kind === "finish")!.finish).toBe("wood");
    expect(g.labels[0].text).toBe("Bedroom");
    expect(g.boxes.filter((b) => b.kind === "gate")).toHaveLength(1);
    expect(g.boxes.filter((b) => b.kind === "compound").length).toBe(7);  // 4 sides, the gate side in two parts, two gate pillars
    // a bed, kept off the west wall that has the door; a ceiling light; down pipes and a tank on the flat roof
    const furniture = g.boxes.filter((b) => b.kind === "furniture");
    expect(furniture.length).toBeGreaterThanOrEqual(4);
    expect(Math.min(...furniture.flatMap((b) => [b.a[0], b.b[0]]))).toBeGreaterThan(1115 + 200);
    expect(g.boxes.filter((b) => b.kind === "light" && !b.wallLight)).toHaveLength(1);  // one ceiling light (wall lights are extra)
    const pipes = g.boxes.filter((b) => b.kind === "pipe");
    expect(pipes).toHaveLength(2);  // where the backend put them: the back (north) corners
    expect(pipes.every((b) => b.a[1] > 4000)).toBe(true);
    expect(g.boxes.find((b) => b.kind === "tank" && b.round)!.z0).toBeGreaterThan(g.height);
  });
});

describe("furniture and site details", () => {
  it("never puts the bed in front of a door, and adds a gate when the site has no recorded entrance", () => {
    const f = fixture(4000);
    (f.model as unknown as { plot: { road_side: string } }).plot = { road_side: "S" };
    f.derived.floors[0].rooms = [{ id: "R", name: "Bedroom", type: "bedroom", polygon: [[1000, 1000], [5000, 1000], [5000, 4000], [1000, 4000]], valid: true, locked: false,
      clear_area: 0, clear_width: 0, clear_depth: 0, clear_rings: [[[[1115, 1115], [4885, 1115], [4885, 3885], [1115, 3885], [1115, 1115]]]], label_pos: [3000, 2500], label: "", area_label: "" }];
    f.derived.plot.boundary = [[0, 0], [8000, 0], [8000, 9000], [0, 9000]];
    const g = buildHouse(f.model, f.derived);
    const bed = g.boxes.find((b) => b.model === "bedDouble")!;
    expect(bed).toBeTruthy();
    // the door is on the west wall between y = 2000 and 2900; the bed must leave the 1 m in front of it free
    const xs = [bed.a[0], bed.b[0]], ys = [bed.a[1], bed.b[1]], h = bed.thickness / 2;
    const left = Math.min(...xs) - (bed.a[0] === bed.b[0] ? h : 0), bottom = Math.min(...ys) - (bed.a[1] === bed.b[1] ? h : 0);
    const top = Math.max(...ys) + (bed.a[1] === bed.b[1] ? h : 0);
    expect(left > 1115 + 900 || top < 2000 || bottom > 2900).toBe(true);
    expect(g.boxes.filter((b) => b.kind === "gate")).toHaveLength(1);
    expect(g.boxes.find((b) => b.kind === "fan" && b.model)).toBeTruthy();
  });
});

describe("car porch, drive and sit-out", () => {
  // a 4 x 3 m sit-out and a 3 x 5.4 m car porch beside it, road on the south
  function site() {
    const f = fixture(4000);
    (f.model as unknown as { plot: { road_side: string } }).plot = { road_side: "S" };
    const rect = (x0: number, y0: number, x1: number, y1: number): [number, number][] => [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]];
    const room = (id: string, type: string, r: [number, number][]) => ({ id, name: id, type, polygon: r.slice(0, 4), valid: true, locked: false, clear_area: 0,
      clear_width: 0, clear_depth: 0, clear_rings: [[r]], label_pos: r[0], label: "", area_label: "" }) as unknown as Derived["floors"][number]["rooms"][number];
    f.derived.floors[0].rooms = [room("Sitout", "sitout", rect(1115, 1115, 4885, 3885)), room("Porch", "car_porch", rect(5115, 1115, 8885, 6385))];
    f.derived.floors[0].openings = [];
    f.derived.floors[0].open_edges = [{ a: [5000, 1000], b: [9000, 1000], rooms: ["Porch"] }];
    f.derived.plot.boundary = [[0, -3000], [12000, -3000], [12000, 12000], [0, 12000]];
    (f.derived.site as unknown as Record<string, unknown>).works = {
      levels: { ground_mm: 0, road_mm: 0, road_assumed: true, plinth_mm: 450, porch_mm: 150 },
      plinth_rings: [[rect(885, 885, 5000, 4115)]],
      parking: { porch_floor_mm: 150, road_level_mm: 0, porch_ids: ["Porch"], gate: [[5000, -3000], [9000, -3000]], issues: [],
        driveway: { polygon: [[5000, 1000], [9000, 1000], [9000, -3000], [5000, -3000]], from_porch: [[5000, 1000], [9000, 1000]], direction: [0, -1], length_mm: 4000 } },
      roof: { kind: "flat", access: "none", stair_cabin: null, tank: null, downpipes: [], issues: [] },
    };
    return buildHouse(f.model, f.derived);
  }
  it("rests the car on the porch floor (not the plinth) and slopes the drive down to the road", () => {
    const g = site();
    const car = g.boxes.find((b) => b.kind === "car" && !b.part)!;
    expect(car.z0).toBe(150);
    expect(g.extrusions.filter((e) => e.kind === "plinth")).toHaveLength(1);  // the plinth comes from the backend, without the porch
    const drive = g.patches.find((p) => p.kind === "drive")!;
    expect(Math.max(...drive.z!)).toBeCloseTo(135);  // at the porch
    expect(Math.min(...drive.z!)).toBeCloseTo(0);    // at the road
    expect(g.boxes.filter((b) => b.kind === "gate")).toHaveLength(1);
  });
  it("puts no table on the sit-out", () => {
    const g = site();
    const inSitout = g.boxes.filter((b) => b.kind === "furniture" && b.a[0] < 4885 && b.a[1] < 3885);
    expect(inSitout.some((b) => /table/i.test(b.model ?? ""))).toBe(false);
    expect(inSitout.some((b) => b.model === "bench")).toBe(true);
    expect(inSitout.filter((b) => !b.model && b.thickness === 450 && b.z1 - b.z0 === 500)).toHaveLength(0);  // the old 450 mm side table
  });
  it("keeps the band behind the sit-out steps clear (nothing in front of the entrance)", () => {
    const f = fixture(4000);
    (f.model as unknown as { plot: { road_side: string } }).plot = { road_side: "S" };
    const ring: [number, number][] = [[1115, 1115], [4885, 1115], [4885, 3885], [1115, 3885], [1115, 1115]];
    f.derived.floors[0].rooms = [{ id: "S", name: "Sit-out", type: "sitout", polygon: ring.slice(0, 4), valid: true, locked: false, clear_area: 0,
      clear_width: 0, clear_depth: 0, clear_rings: [[ring]], label_pos: [3000, 2500], label: "", area_label: "" } as unknown as Derived["floors"][number]["rooms"][number]];
    f.derived.floors[0].openings = [];
    f.derived.floors[0].open_edges = [{ a: [1000, 1000], b: [5000, 1000], rooms: ["S"] }];  // the open front, where the steps are
    const items = buildHouse(f.model, f.derived).boxes.filter((b) => b.model && b.kind === "furniture");
    expect(items.length).toBeGreaterThan(0);
    for (const b of items) expect(Math.min(b.a[1], b.b[1]) - b.thickness / 2).toBeGreaterThanOrEqual(1115 + 1200 - 1);
  });
});

describe("stairs between floors", () => {
  it("opens the upper slab over the staircase below", () => {
    const f = fixture(4000);
    const ring: [number, number][] = [[1115, 1115], [3000, 1115], [3000, 3885], [1115, 3885], [1115, 1115]];
    const stair = { id: "ST", name: "Staircase", type: "staircase", polygon: ring.slice(0, 4), valid: true, locked: false, clear_area: 0, clear_width: 0,
      clear_depth: 0, clear_rings: [[ring]], label_pos: [2000, 2500], label: "", area_label: "" } as unknown as Derived["floors"][number]["rooms"][number];
    f.derived.floors[0].rooms = [stair];
    f.derived.floors.push({ ...f.derived.floors[0], floor_id: "F2", rooms: [{ ...stair, id: "ST2" }] });
    (f.model.building.floors as unknown[]).push({ ...f.model.building.floors[0], id: "F2", elevation: 3000 });
    const g = buildHouse(f.model, f.derived);
    const slab = g.extrusions.find((e) => e.kind === "slab" && e.floor === 1)!;
    expect(slab.rings.length).toBe(2);  // the outline plus the opening over the stair
    expect(g.extrusions.some((e) => e.kind === "finish" && e.floor === 1 && e.room === "staircase")).toBe(false);
  });
  it("opens the slab only over the flights; the stair's lobby has a floor upstairs; you stand at the stair door", () => {
    const f = fixture(4000);
    const ring: [number, number][] = [[1115, 1115], [3000, 1115], [3000, 5885], [1115, 5885], [1115, 1115]];
    const well: [number, number][] = [[1115, 2500], [3000, 2500], [3000, 5885], [1115, 5885]];  // flights and landing; lobby below 2500
    const stair = { id: "ST", name: "Staircase", type: "staircase", polygon: ring.slice(0, 4), valid: true, locked: false, clear_area: 0, clear_width: 0,
      clear_depth: 0, clear_rings: [[ring]], label_pos: [2000, 3500], label: "", area_label: "",
      stair: { tread_lines: [[[1115, 2500], [1600, 2500]], [[2500, 2500], [3000, 2500]]], gap_lines: [], arrow: [], fits: true, well, entry: [3000, 1800], lobby: 1385 } } as unknown as Derived["floors"][number]["rooms"][number];
    f.derived.floors[0].rooms = [stair];
    f.derived.floors.push({ ...f.derived.floors[0], floor_id: "F2", rooms: [{ ...stair, id: "ST2", stair: undefined }] });
    (f.model.building.floors as unknown[]).push({ ...f.model.building.floors[0], id: "F2", elevation: 3000 });
    const g = buildHouse(f.model, f.derived);
    const slab = g.extrusions.find((e) => e.kind === "slab" && e.floor === 1)!;
    const hole = slab.rings[1];
    expect(Math.min(...hole.map((q) => q[1]))).toBe(2500);  // not over the lobby
    const lobby = g.extrusions.find((e) => e.kind === "finish" && e.floor === 1 && e.room === "staircase")!;
    expect(Math.max(...lobby.rings[0].map((q) => q[1]))).toBe(2500);
    const walk = g.labels.find((l) => l.floor === 0 && l.text === "Staircase")!.walk!;
    expect(walk.at[0]).toBeLessThan(3000);  // just inside the doorway
  });
});

describe("road", () => {
  it("has a dashed white centre line", () => {
    const f = fixture(4000);
    (f.derived.site as unknown as { roads: unknown[] }).roads = [{ polygon: [[0, -6000], [20000, -6000], [20000, 0], [0, 0]] }];
    const g = buildHouse(f.model, f.derived);
    const marks = g.patches.filter((p) => p.kind === "mark");
    expect(marks.length).toBeGreaterThan(2);
    expect(marks.every((m) => Math.abs((m.ring[0][1] + m.ring[2][1]) / 2 + 3000) < 1)).toBe(true);
  });
});

describe("sloping plot", () => {
  it("the ground rises evenly from the road side, like the backend's ground_level", async () => {
    const { groundLevel } = await import("./house3d");
    const plot: [number, number][] = [[0, 0], [12000, 0], [12000, 18000], [0, 18000]];
    expect(groundLevel(plot, "S", 900, [6000, 9000])).toBeCloseTo(450);
    expect(groundLevel(plot, "N", 900, [6000, 18000])).toBe(0);
    expect(groundLevel(plot, "E", 900, [3000, 5000])).toBeCloseTo(675);
  });
});

describe("sloping plot in 3D", () => {
  it("the house stands on a level pad: no sloped ground passes through it, a retaining wall holds the slope", () => {
    const { model, derived } = fixture(4000);
    (model as unknown as { plot: object }).plot = { road_side: "S", back_level_mm: 1500 };
    (derived.plot as unknown as { boundary: [number, number][] }).boundary = [[-5000, -6000], [11000, -6000], [11000, 12000], [-5000, 12000]];
    const g = buildHouse(model, derived);
    const yards = g.patches.filter((p) => p.kind === "yard");
    const slope = yards.find((p) => p.holes?.length)!, pad = yards.find((p) => !p.holes)!;
    expect(pad.z?.every((z) => z === 0)).toBe(true);
    const [hx0, hy0, hx1, hy1] = [885, 885, 5115, 4115];  // the house footprint
    const [px0, py0] = [Math.min(...slope.holes![0].map((p) => p[0])), Math.min(...slope.holes![0].map((p) => p[1]))];
    const [px1, py1] = [Math.max(...slope.holes![0].map((p) => p[0])), Math.max(...slope.holes![0].map((p) => p[1]))];
    expect(px0 < hx0 && py0 < hy0 && px1 > hx1 && py1 > hy1).toBe(true);  // the hole in the slope covers the whole house
    expect(g.boxes.filter((b) => b.kind === "retaining").length).toBeGreaterThan(3);
  });
});

it("a label box is clear of a line only when the line misses it", () => {
  expect(segHitsRect([0, 5, 20, 5], 2, 2, 8, 8)).toBe(true);    // straight through
  expect(segHitsRect([3, 3, 4, 4], 2, 2, 8, 8)).toBe(true);     // wholly inside
  expect(segHitsRect([0, 0, 1, 20], 2, 2, 8, 8)).toBe(false);   // passes beside it
  expect(segHitsRect([0, 12, 12, 0], 2, 2, 8, 8)).toBe(true);   // across a corner region
  expect(segHitsRect([0, 20, 20, 9], 2, 2, 8, 8)).toBe(false);  // below it
  expect(inRing([5, 5], [[0, 0], [10, 0], [10, 10], [0, 10]])).toBe(true);
  expect(inRing([15, 5], [[0, 0], [10, 0], [10, 10], [0, 10]])).toBe(false);
});

it("a room's wall paint covers under and over a window, above a door, and leaves the openings clear", () => {
  type R = Derived["floors"][number]["rooms"][number];
  type O = Derived["floors"][number]["openings"][number];
  const room = { id: "R1", name: "Bed", type: "bedroom", valid: true, wall_colour: "#c9d6c3",
    clear_rings: [[[[0, 0], [3000, 0], [3000, 3000], [0, 3000]]]] } as unknown as R;
  const win = { id: "O1", kind: "window", tag: "W1", room_id: "R1", start: [1000, -115], end: [2000, -115], width: 1000, sill_height: 900, height: 1200,
    thickness: 230, valid: true } as unknown as O;
  const door = { id: "O2", kind: "door", tag: "D1", room_id: "R1", start: [3115, 500], end: [3115, 1400], width: 900, sill_height: 0, height: 2100,
    thickness: 230, valid: true } as unknown as O;
  const coat = paintCoat(room, [win, door], 0, 3000, 0);
  expect(coat.every((b) => b.kind === "paint" && b.color === "#c9d6c3")).toBe(true);
  const south = coat.filter((b) => b.a[1] === 6 && b.b[1] === 6);  // the window wall: beside, under, over, beside
  expect(south.map((b) => [Math.min(b.a[0], b.b[0]), Math.max(b.a[0], b.b[0]), b.z0, b.z1]).sort()).toEqual(
    [[0, 1000, 0, 3000], [1000, 2000, 0, 900], [1000, 2000, 2100, 3000], [2000, 3000, 0, 3000]].sort());
  const east = coat.filter((b) => b.a[0] === 2994 && b.b[0] === 2994);  // the door wall: nothing below the head
  expect(east).toHaveLength(3);
  expect(east.some((b) => b.z0 < 2100 && Math.max(b.a[1], b.b[1]) > 500 && Math.min(b.a[1], b.b[1]) < 1400)).toBe(false);
  expect(coat).toHaveLength(9);
});

