// Everyday site calculations for a contractor. All are common rules of thumb (stated with each), not a design: the
// engineer confirms quantities before ordering.

export const FT = 0.3048;            // m per foot
export const SQFT = FT * FT;         // m2 per sq ft
export const CENT_SQFT = 435.6;      // 1 cent = 435.6 sq ft (1/100 acre)
export const BAG_M3 = 50 / 1440;     // one 50 kg cement bag, as volume (cement 1440 kg/m3) = 0.0347 m3

/** Feet + inches to metres. */
export const ftInToM = (ft: number, inch = 0) => (ft + inch / 12) * FT;
/** Metres to [feet, inches] (inches to the nearest 1/2). */
export function mToFtIn(m: number): [number, number] {
  const total = m / FT * 12;
  let ft = Math.floor(total / 12), inch = Math.round((total - ft * 12) * 2) / 2;
  if (inch >= 12) { ft += 1; inch -= 12; }
  return [ft, inch];
}
/** An area in m2 as sq ft, m2 and cents. */
export const area = (m2: number) => ({ m2, sqft: m2 / SQFT, cents: m2 / SQFT / CENT_SQFT });

export const MIXES = { M20: [1, 1.5, 3], M15: [1, 2, 4], M10: [1, 3, 6], M7_5: [1, 4, 8] } as const;
export type Mix = keyof typeof MIXES;

/** Concrete by nominal mix: wet volume x 1.54 (dry volume), split by the mix ratio. */
export function concrete(volumeM3: number, mix: Mix) {
  const [c, s, a] = MIXES[mix];
  const dry = volumeM3 * 1.54;
  const parts = c + s + a;
  const cementM3 = dry * c / parts;
  return { bags: cementM3 / BAG_M3, sandM3: dry * s / parts, aggregateM3: dry * a / parts };
}

/** Units in a wall (with 10 mm mortar joints) and the mortar: wet mortar x 1.33 (dry volume), cement:sand ratio. */
export function masonry(lengthM: number, heightM: number, thickM: number, unit: [number, number, number], mortar: [number, number] = [1, 6]) {
  const wall = lengthM * heightM * thickM;
  const [l, w, h] = unit.map((v) => v / 1000);  // mm -> m
  const withJoint = (l + 0.01) * (w + 0.01) * (h + 0.01);
  const units = wall / withJoint;
  const mortarWet = wall - units * l * w * h;
  const dry = mortarWet * 1.33;
  const [c, s] = mortar;
  return { units: Math.ceil(units * 1.05), wallM3: wall, bags: dry * c / (c + s) / BAG_M3, sandM3: dry * s / (c + s) };  // +5% breakage
}

/** Plaster: area x thickness, wet to dry x 1.33, plus 20% for joints and uneven walls. */
export function plaster(areaM2: number, thickMm = 12, mortar: [number, number] = [1, 4]) {
  const dry = areaM2 * thickMm / 1000 * 1.33 * 1.2;
  const [c, s] = mortar;
  return { bags: dry * c / (c + s) / BAG_M3, sandM3: dry * s / (c + s) };
}

/** Paint litres: area x coats / coverage per litre per coat (about 10 m2 for emulsion; check the tin). */
export const paint = (areaM2: number, coats = 2, coverage = 10) => areaM2 * coats / coverage;

/** Steel bar weight: d2 / 162 kg per metre (d in mm). */
export const steelKg = (diaMm: number, lengthM: number) => diaMm * diaMm / 162 * lengthM;

/** Tiles for an area, with waste for cutting. */
export function tiles(areaM2: number, tileMm: [number, number], wastePct = 5, perBox = 0) {
  const n = Math.ceil(areaM2 / (tileMm[0] / 1000 * tileMm[1] / 1000) * (1 + wastePct / 100));
  return { tiles: n, boxes: perBox > 0 ? Math.ceil(n / perBox) : 0 };
}

/** Water: tank litres from inside size; a day's need at 135 litres per person (IS 1172, houses with full flushing). */
export const tankLitres = (l: number, b: number, h: number) => l * b * h * 1000;
export const dailyNeed = (people: number, perPerson = 135) => people * perPerson;

// building schedule: weeks per stage for a 1000 sq ft floor, scaled by size; walls and the roof slab repeat for each floor.
// Rules of thumb for planning only: labour, rain and money set the real pace.
export const STAGES = [
  { key: "setout", weeks: 1, perFloor: false }, { key: "foundation", weeks: 4, perFloor: false },
  { key: "walls", weeks: 5, perFloor: true }, { key: "slab", weeks: 4, perFloor: true },
  { key: "conduits", weeks: 2, perFloor: false }, { key: "plaster", weeks: 4, perFloor: false },
  { key: "floor", weeks: 4, perFloor: false }, { key: "joinery", weeks: 2, perFloor: false },
  { key: "paint", weeks: 3, perFloor: false }, { key: "fittings", weeks: 2, perFloor: false },
] as const;
export type StageKey = (typeof STAGES)[number]["key"];

export function schedule(totalSqft: number, floors: number, start: Date) {
  const fl = Math.max(1, Math.round(floors));
  const k = Math.max(0.6, Math.pow(totalSqft / fl / 1000, 0.7));  // bigger floors take longer, not in proportion
  const rows: { key: StageKey; floor: number; weeks: number; from: Date; to: Date; monsoon: boolean }[] = [];
  let t = start.getTime();
  const WEEK = 7 * 864e5;
  for (const s of STAGES) {
    for (let f = 0; f < (s.perFloor ? fl : 1); f++) {
      const weeks = Math.max(1, Math.round(s.weeks * (s.key === "setout" ? 1 : k) * (s.perFloor || s.key === "foundation" ? 1 : Math.sqrt(fl))));
      const from = new Date(t), to = new Date(t + weeks * WEEK);
      // the south-west monsoon (June to September) slows foundations, roof concreting and outside plaster
      const wet = ["foundation", "slab", "plaster", "paint"].includes(s.key) && [from, to].some((d) => d.getMonth() >= 5 && d.getMonth() <= 8);
      rows.push({ key: s.key, floor: f, weeks, from, to, monsoon: wet });
      t = to.getTime();
    }
  }
  return { rows, weeks: Math.round((t - start.getTime()) / WEEK), end: new Date(t) };
}
