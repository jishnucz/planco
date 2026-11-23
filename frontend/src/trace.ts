import type { DrawingReading, RoomType } from "./types";

export type TraceUnit = "m" | "cm" | "ft";
/** A room the user drew over their picture: corners in picture pixels, sizes as typed (in `unit`). */
export interface TracedRoom { id: number; name: string; type: RoomType; x0: number; y0: number; x1: number; y1: number; a: string; b: string }

const PER: Record<TraceUnit, number> = { m: 1, cm: 0.01, ft: 0.3048 };

/** A typed length in metres, or null when empty or not a positive number. */
export function toMetres(text: string, unit: TraceUnit): number | null {
  const v = Number(text.trim().replace(",", "."));
  return text.trim() && Number.isFinite(v) && v > 0 ? v * PER[unit] : null;
}

/** The nearest of `lines` within `tol`, else `v`: traced edges line up with the rooms already drawn. */
export function snapTo(v: number, lines: number[], tol: number): number {
  let best = v, d = tol;
  for (const s of lines) if (Math.abs(s - v) <= d) { best = s; d = Math.abs(s - v); }
  return best;
}

/** Metres per picture pixel from a line drawn along a written measurement. */
export function scaleFrom(p: [number, number][], length: string, unit: TraceUnit): number | null {
  const m = toMetres(length, unit);
  if (p.length !== 2 || !m) return null;
  const px = Math.hypot(p[1][0] - p[0][0], p[1][1] - p[0][1]);
  return px > 5 ? m / px : null;
}

/** Rooms that have neither a typed size nor a scale to measure them with. */
export const unsized = (rooms: TracedRoom[], unit: TraceUnit, scale: number | null) =>
  rooms.filter((r) => !scale && !(toMetres(r.a, unit) && toMetres(r.b, unit)));

/** The traced rooms as a drawing reading: outlines as boxes (0-1000 of the picture, [ymin, xmin, ymax, xmax]), sizes as
 *  typed (the longer one along the longer side of the box) or measured with the scale less one wall. Positions are solved
 *  on the server from the boxes and sizes, exactly as for a reading made by the AI. */
export function tracedReading(rooms: TracedRoom[], imgW: number, imgH: number, unit: TraceUnit, scale: number | null, wallM: number): DrawingReading {
  const out = rooms.map((r) => {
    const [x0, x1] = [Math.min(r.x0, r.x1), Math.max(r.x0, r.x1)], [y0, y1] = [Math.min(r.y0, r.y1), Math.max(r.y0, r.y1)];
    const a = toMetres(r.a, unit), b = toMetres(r.b, unit);
    let w: number | null = null, l: number | null = null;
    if (a && b) {
      const across = x1 - x0, down = y1 - y0;
      // a near-square box keeps the order typed; otherwise the longer size goes along the longer side
      [w, l] = Math.abs(across - down) < 0.1 * Math.max(across, down) ? [a, b] : across > down ? [Math.max(a, b), Math.min(a, b)] : [Math.min(a, b), Math.max(a, b)];
    } else if (scale) {
      w = Math.max((x1 - x0) * scale - wallM, 0.3);
      l = Math.max((y1 - y0) * scale - wallM, 0.3);
    }
    const r3 = (v: number | null) => (v == null ? null : Math.round(v * 1000) / 1000);
    return {
      name: r.name.trim() || "Room", type: r.type, width_m: r3(w), length_m: r3(l), x_m: null, y_m: null, floor: 0,
      as_written: a && b ? `${r.a} x ${r.b} ${unit}` : "",
      box: [y0 / imgH * 1000, x0 / imgW * 1000, y1 / imgH * 1000, x1 / imgW * 1000].map((v) => Math.round(v * 10) / 10),
    };
  });
  const xs = rooms.flatMap((r) => [r.x0, r.x1]), ys = rooms.flatMap((r) => [r.y0, r.y1]);
  const overall = (span: number) => (scale && rooms.length ? Math.round(span * scale * 100) / 100 : null);
  return {
    kind: "floor_plan", units_seen: unit === "ft" ? "feet" : "metres", confidence: "high",
    plot: { width_m: null, depth_m: null, side_ab_m: null, side_bc_m: null, side_cd_m: null, side_da_m: null, diagonal_ac_m: null, diagonal_bd_m: null, road_side: null, road_width_m: null },
    setbacks: { front_m: null, rear_m: null, left_m: null, right_m: null },
    rooms: out,
    house: { bedrooms: rooms.filter((r) => r.type === "bedroom").length || null, toilets: rooms.filter((r) => r.type === "bath").length || null, floors: 1,
      width_m: overall(Math.max(...xs) - Math.min(...xs)), depth_m: overall(Math.max(...ys) - Math.min(...ys)) },
    notes: ["Rooms traced by you over your drawing; no AI was used."], unreadable: [],
  };
}
