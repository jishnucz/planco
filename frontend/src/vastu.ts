// Where the main rooms sit, read against common Vastu guidance. An optional, traditional check that the family asks
// about: never a Panchayat rule, and never applied to the plan without the user.
// Source: JK Cement, "Vastu Shastra for Home" (jkcement.com/blog/vastu/vastu-shastra-for-home): entrance N/E/NE (not SW),
// kitchen SE (not NE), master bedroom SW (not NE), bedrooms W, pooja NE (not SW), toilets E/NW (not NE), stairs S/W
// (not NE), living N, the centre kept open. Schools differ, and Kerala's Thachu Shastra can differ again.
import type { Derived, DerivedFloor, DerivedRoom, XY } from "./types";

export type Dir = "N" | "NE" | "E" | "SE" | "S" | "SW" | "W" | "NW" | "C";
export type Verdict = "good" | "ok" | "avoid";
export interface VastuItem { what: string; kind: string; floor: string; zone: Dir; verdict: Verdict; best: Dir[] }
export interface VastuResult { items: VastuItem[]; good: number; avoid: number }

const RULES: Record<string, { best: Dir[]; avoid: Dir[] }> = {
  entrance: { best: ["N", "E", "NE"], avoid: ["SW"] },
  kitchen: { best: ["SE"], avoid: ["NE", "C"] },
  master: { best: ["SW"], avoid: ["NE", "C"] },
  bedroom: { best: ["W"], avoid: ["C"] },
  prayer: { best: ["NE"], avoid: ["SW"] },
  bath: { best: ["E", "NW"], avoid: ["NE", "C"] },
  staircase: { best: ["S", "W"], avoid: ["NE", "C"] },
  living: { best: ["N"], avoid: [] },
};
// the nine parts of the house, south row first, west to east
const GRID: Dir[][] = [["SW", "S", "SE"], ["W", "C", "E"], ["NW", "N", "NE"]];

/** A sheet point in (east, north) metres-or-mm, with true north `north` degrees clockwise from sheet up. */
const toTrue = ([x, y]: XY, north: number): XY => {
  const a = (north * Math.PI) / 180;
  return [x * Math.cos(a) - y * Math.sin(a), x * Math.sin(a) + y * Math.cos(a)];
};
const middle = (pts: XY[]): XY => [pts.reduce((s, p) => s + p[0], 0) / pts.length, pts.reduce((s, p) => s + p[1], 0) / pts.length];

function zoner(floor: DerivedFloor, north: number) {
  const pts = (floor.footprint_rings.flat(2).length ? floor.footprint_rings.flat(2) : floor.rooms.flatMap((r) => r.polygon)).map((p) => toTrue(p, north));
  const e0 = Math.min(...pts.map((p) => p[0])), e1 = Math.max(...pts.map((p) => p[0]));
  const n0 = Math.min(...pts.map((p) => p[1])), n1 = Math.max(...pts.map((p) => p[1]));
  const third = (v: number, lo: number, hi: number) => Math.min(2, Math.max(0, Math.floor((3 * (v - lo)) / Math.max(hi - lo, 1))));
  return (p: XY): Dir => { const [e, n] = toTrue(p, north); return GRID[third(n, n0, n1)][third(e, e0, e1)]; };
}

const judge = (kind: string, zone: Dir): Verdict => (RULES[kind].best.includes(zone) ? "good" : RULES[kind].avoid.includes(zone) ? "avoid" : "ok");

/** Each checked room (and the main door) with the part of the house it is in and how that reads in common Vastu guidance. */
export function vastu(derived: Derived, northDeg: number): VastuResult {
  const items: VastuItem[] = [];
  const floors = derived.floors.filter((f) => f.rooms.length);
  const bedrooms = floors.flatMap((f) => f.rooms.filter((r) => r.type === "bedroom"));
  const master = bedrooms.find((r) => /master/i.test(r.name)) ?? [...bedrooms].sort((a, b) => b.clear_area - a.clear_area)[0];
  const stairSeen = new Set<string>();
  for (const f of floors) {
    const zone = zoner(f, northDeg);
    const add = (what: string, kind: string, p: XY) => { const z = zone(p); items.push({ what, kind, floor: f.name, zone: z, verdict: judge(kind, z), best: RULES[kind].best }); };
    for (const r of f.rooms) {
      const kind = r === master ? "master" : r.type;
      if (!RULES[kind]) continue;
      if (kind === "staircase") { if (stairSeen.has("stair")) continue; stairSeen.add("stair"); }  // one stair, checked where it starts
      add(r.name, kind, middle(r.polygon));
    }
    if (f === floors[0]) {
      const byId = new Map<string, DerivedRoom>(f.rooms.map((r) => [r.id, r]));
      const doors = f.openings.filter((o) => o.kind === "door" && o.start && o.end);
      // the app's own main door: the living room's door to the outside or to the sit-out (geometry/openings_auto.py)
      const main = doors.find((o) => byId.get(o.room_id)?.type === "living" && (!o.other_room || byId.get(o.other_room)?.type === "sitout"))
        ?? doors.find((o) => !o.other_room);
      if (main) add("Main entrance", "entrance", middle([main.start!, main.end!]));
    }
  }
  return { items, good: items.filter((i) => i.verdict === "good").length, avoid: items.filter((i) => i.verdict === "avoid").length };
}
