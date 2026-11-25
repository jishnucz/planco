import type { Derived } from "./types";

/** Usual room sizes for a home of a given size, learned from ResPlan: 17,000 real home plans from South Asian listings
 *  (Abouagour & Garyfallidis 2025, github.com/m-agour/ResPlan, data CC BY 4.0). Fitted on its training split:
 *  ln(room clear m²) = a + b·ln(house m² of rooms) + c·bedrooms; "usual" is the middle 80 % of real rooms (q10..q90).
 *  Checked on its 1,632 held-out plans: 78-80 % of real rooms fall inside. Clear areas inside the walls, as ResPlan traces them.
 *  The script and its results: testing/resplan/train.py (kept local). */
const MODEL = {
  bedroom: { a: -0.0541, b: 0.743, c: -0.2063, q10: -0.1929, q90: 0.2148 },
  bath: { a: -1.9027, b: 0.8032, c: -0.1316, q10: -0.3269, q90: 0.2962 },
  kitchen: { a: -1.6095, b: 0.952, c: -0.2088, q10: -0.2804, q90: 0.2725 },
  living: { a: -0.7458, b: 1.0003, c: -0.1068, q10: -0.1441, q90: 0.1894 },  // ResPlan's "living" is the whole shared area
};
export type SizeKind = keyof typeof MODEL;
export interface SizeNote { id: string; name: string; kind: SizeKind; floor: string; area: number; lo: number; hi: number; verdict: "small" | "usual" | "large" }

const OPEN = new Set(["sitout", "car_porch"]);  // ResPlan's house area is inside the rooms: open verandahs and porches are left out
const SHARED = new Set(["living", "dining", "passage"]);

/** Each bedroom, bath and kitchen, and the living / dining / passage area together, against the usual range (all mm² -> m²). */
export function roomSizes(derived: Derived): { house: number; bedrooms: number; items: SizeNote[] } {
  const rooms = derived.floors.flatMap((f) => f.rooms.filter((r) => r.valid && !OPEN.has(r.type)).map((r) => ({ r, floor: f.name })));
  const house = rooms.reduce((s, { r }) => s + r.clear_area, 0) / 1e6;
  const bedrooms = rooms.filter(({ r }) => r.type === "bedroom").length;
  if (house < 15) return { house, bedrooms, items: [] };
  const judge = (kind: SizeKind, area: number) => {
    const m = MODEL[kind], mid = Math.exp(m.a + m.b * Math.log(house) + m.c * bedrooms);
    const lo = mid * Math.exp(m.q10), hi = mid * Math.exp(m.q90);
    return { lo, hi, verdict: (area < lo ? "small" : area > hi ? "large" : "usual") as SizeNote["verdict"] };
  };
  const items: SizeNote[] = rooms.filter(({ r }) => r.type === "bedroom" || r.type === "bath" || r.type === "kitchen")
    .map(({ r, floor }) => { const area = r.clear_area / 1e6; return { id: r.id, name: r.name, kind: r.type as SizeKind, floor, area, ...judge(r.type as SizeKind, area) }; });
  const shared = rooms.filter(({ r }) => SHARED.has(r.type));
  if (shared.length) {
    const area = shared.reduce((s, { r }) => s + r.clear_area, 0) / 1e6;
    items.unshift({ id: "shared", name: "", kind: "living", floor: "", area, ...judge("living", area) });
  }
  return { house, bedrooms, items };
}
