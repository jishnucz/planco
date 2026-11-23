// Electrical and plumbing points for a floor, by common Kerala house practice (rules of thumb for the contractor,
// not an electrical or plumbing design: the electrician and plumber decide the final layout).
import type { DerivedFloor, DerivedService, XY } from "./types";

export type MepKind = "DB" | "SB" | "L" | "F" | "S" | "P" | "EF" | "WC" | "WB" | "SH" | "KS" | "T";
export interface MepPoint { kind: MepKind; at: XY }

export const MEP_NAMES: Record<MepKind, { en: string; ml: string }> = {
  DB: { en: "Main distribution board", ml: "മെയിൻ ഡിസ്ട്രിബ്യൂഷൻ ബോർഡ്" },
  SB: { en: "Switch board", ml: "സ്വിച്ച് ബോർഡ്" },
  L: { en: "Light point", ml: "ലൈറ്റ് പോയിന്റ്" },
  F: { en: "Fan point", ml: "ഫാൻ പോയിന്റ്" },
  S: { en: "6A socket", ml: "6A സോക്കറ്റ്" },
  P: { en: "16A power socket", ml: "16A പവർ സോക്കറ്റ്" },
  EF: { en: "Exhaust fan", ml: "എക്സ്ഹോസ്റ്റ് ഫാൻ" },
  WC: { en: "Toilet (WC)", ml: "ക്ലോസറ്റ് (WC)" },
  WB: { en: "Wash basin", ml: "വാഷ് ബേസിൻ" },
  SH: { en: "Shower", ml: "ഷവർ" },
  KS: { en: "Kitchen sink", ml: "കിച്ചൺ സിങ്ക്" },
  T: { en: "Tap", ml: "ടാപ്പ്" },
};

// per room type: 6A sockets, 16A power sockets (AC, geyser, fridge, washing machine...), and the fittings on the walls
const ROOM: Record<string, { s: number; p: number; wall: MepKind[] }> = {
  living: { s: 4, p: 1, wall: [] }, dining: { s: 2, p: 0, wall: ["WB"] }, bedroom: { s: 3, p: 1, wall: [] },
  study: { s: 3, p: 0, wall: [] }, kitchen: { s: 3, p: 2, wall: ["KS", "EF"] }, work_area: { s: 1, p: 1, wall: ["T"] },
  bath: { s: 0, p: 1, wall: ["WC", "WB", "SH", "EF"] }, sitout: { s: 1, p: 0, wall: [] }, prayer: { s: 1, p: 0, wall: [] },
  store: { s: 1, p: 0, wall: [] }, passage: { s: 1, p: 0, wall: [] }, staircase: { s: 0, p: 0, wall: [] },
  car_porch: { s: 0, p: 1, wall: [] }, other: { s: 1, p: 0, wall: [] },
};
const WET = new Set(["bath", "kitchen", "work_area"]);

export function mepLayout(floor: DerivedFloor, services: DerivedService[] = [], ground = false): { points: MepPoint[]; drains: XY[][] } {
  const points: MepPoint[] = [];
  const drains: XY[][] = [];
  let db = false;
  const sitouts = new Set(floor.rooms.filter((r) => r.type === "sitout").map((r) => r.id));
  for (const r of floor.rooms) {
    const ring = r.clear_rings[0]?.[0];
    if (!r.valid || !ring) continue;
    const xs = ring.map((p) => p[0]), ys = ring.map((p) => p[1]);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const c: XY = [(x0 + x1) / 2, (y0 + y1) / 2], W = x1 - x0, D = y1 - y0;
    const spec = ROOM[r.type] ?? ROOM.other;
    // the switch board beside the first door into the room, on the room side
    const doors = floor.openings.filter((o) => o.valid && o.start && o.end && (o.kind === "door" || o.kind === "opening") && (o.room_id === r.id || o.other_room === r.id));
    // a point beside a door, `along` past its end, 200 mm into this room
    const beside = (o: (typeof doors)[number], along: number): XY => {
      const [a, b] = [o.start!, o.end!], len = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
      const u: XY = [(b[0] - a[0]) / len, (b[1] - a[1]) / len], n: XY = [-u[1], u[0]];
      const m: XY = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], into = (c[0] - m[0]) * n[0] + (c[1] - m[1]) * n[1] > 0 ? 1 : -1;
      return [b[0] + u[0] * along + n[0] * into * 200, b[1] + u[1] * along + n[1] * into * 200];
    };
    if (doors[0] && r.type !== "car_porch") points.push({ kind: "SB", at: beside(doors[0], 200) });  // switch board by the way in
    // the main board inside the main entrance: the living room's door from the sit-out or the outside
    const front = (o: (typeof doors)[number]) => { const other = o.room_id === r.id ? o.other_room : o.room_id; return !other || sitouts.has(other); };
    const main = ground && !db && r.type === "living" ? doors.find(front) : undefined;
    if (main) { points.push({ kind: "DB", at: beside(main, 550) }); db = true; }
    // lights and fans on the ceiling
    const fan = ["living", "dining", "bedroom", "study"].includes(r.type) && Math.min(W, D) >= 2400;
    if (fan) points.push({ kind: "F", at: c }, { kind: "L", at: [c[0] + Math.min(W / 4, 900), c[1]] });
    else points.push({ kind: "L", at: c });
    if (Math.max(W, D) > 5000) points.push({ kind: "L", at: W >= D ? [x0 + W / 6, c[1]] : [c[0], y0 + D / 6] });
    // sockets and fittings spread round the walls, 150 mm in from the face
    const wallSpots: XY[] = [[c[0], y0 + 150], [x1 - 150, c[1]], [c[0], y1 - 150], [x0 + 150, c[1]],
      [x0 + W * 0.25, y0 + 150], [x1 - 150, y0 + D * 0.25], [x1 - W * 0.25, y1 - 150], [x0 + 150, y1 - D * 0.25]];
    const kinds: MepKind[] = [...spec.wall, ...Array(spec.p).fill("P"), ...Array(spec.s).fill("S")];
    kinds.forEach((k, i) => points.push({ kind: k, at: wallSpots[i % wallSpots.length] }));
    // drains from wet rooms to the septic tank (toilets) or the waste pit / soak pit (kitchen and washing water)
    if (ground && WET.has(r.type)) {
      const want = r.type === "bath" ? ["septic_tank"] : ["waste_pit", "soak_pit", "septic_tank"];
      const to = want.map((k) => services.find((s) => s.kind === k)).find(Boolean) ?? services.find((s) => s.kind === "septic_tank");
      if (to) drains.push([c, [c[0], to.center[1]], to.center]);
    }
  }
  return { points, drains };
}

export function mepCounts(points: MepPoint[]): [MepKind, number][] {
  const n = new Map<MepKind, number>();
  for (const p of points) n.set(p.kind, (n.get(p.kind) ?? 0) + 1);
  return (Object.keys(MEP_NAMES) as MepKind[]).filter((k) => n.has(k)).map((k) => [k, n.get(k)!]);
}
