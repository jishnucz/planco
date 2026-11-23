// Screen <-> world transforms and hit testing. Geometry stays in world millimetres;
// only this module knows about screen pixels. World +Y is up, screen +Y is down.
import type { XY } from "./types";

export interface View { cx: number; cy: number; scale: number; width: number; height: number } // scale: px per mm

export function toScreen(v: View, x: number, y: number): XY {
  return [(x - v.cx) * v.scale + v.width / 2, (v.cy - y) * v.scale + v.height / 2];
}

export function toWorld(v: View, sx: number, sy: number): XY {
  return [(sx - v.width / 2) / v.scale + v.cx, v.cy - (sy - v.height / 2) / v.scale];
}

export function zoomAt(v: View, sx: number, sy: number, factor: number): View {
  const [wx, wy] = toWorld(v, sx, sy);
  const scale = Math.min(Math.max(v.scale * factor, 0.005), 2);
  // keep the world point under the cursor fixed
  const cx = wx - (sx - v.width / 2) / scale;
  const cy = wy + (sy - v.height / 2) / scale;
  return { ...v, scale, cx, cy };
}

export function fit(v: View, bounds: [number, number, number, number], margin = 60): View {
  const [minx, miny, maxx, maxy] = bounds;
  const w = Math.max(maxx - minx, 1);
  const h = Math.max(maxy - miny, 1);
  const scale = Math.min((v.width - 2 * margin) / w, (v.height - 2 * margin) / h);
  return { ...v, scale: Math.max(scale, 0.005), cx: (minx + maxx) / 2, cy: (miny + maxy) / 2 };
}

export function pointInPolygon(p: XY, poly: XY[]): boolean {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i];
    const [xj, yj] = poly[j];
    if ((yi > p[1]) !== (yj > p[1]) && p[0] < ((xj - xi) * (p[1] - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

/** Distance from p to segment ab and the parameter t (0..1) of the closest point. */
export function distToSegment(p: XY, a: XY, b: XY): { d: number; t: number } {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const len2 = dx * dx + dy * dy;
  let t = len2 === 0 ? 0 : ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len2;
  t = Math.max(0, Math.min(1, t));
  const qx = a[0] + t * dx;
  const qy = a[1] + t * dy;
  return { d: Math.hypot(p[0] - qx, p[1] - qy), t };
}

/** Sheet side (S/E/N/W) faced by a counter-clockwise polygon edge a->b, or null if oblique. */
export function edgeSide(a: XY, b: XY): "S" | "E" | "N" | "W" | null {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  if (Math.abs(dy) < 1e-6 && dx > 0) return "S";
  if (Math.abs(dx) < 1e-6 && dy > 0) return "E";
  if (Math.abs(dy) < 1e-6 && dx < 0) return "N";
  if (Math.abs(dx) < 1e-6 && dy < 0) return "W";
  return null;
}

/** Nearest polygon edge to a point: index, distance and offset along the edge (mm). */
export function nearestEdge(p: XY, poly: XY[]): { edge: number; d: number; along: number; length: number } {
  let best = { edge: -1, d: Infinity, along: 0, length: 0 };
  for (let i = 0; i < poly.length; i++) {
    const a = poly[i];
    const b = poly[(i + 1) % poly.length];
    const { d, t } = distToSegment(p, a, b);
    const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (d < best.d) best = { edge: i, d, along: t * length, length };
  }
  return best;
}

export function boundsOf(points: XY[]): [number, number, number, number] {
  let minx = Infinity, miny = Infinity, maxx = -Infinity, maxy = -Infinity;
  for (const [x, y] of points) {
    minx = Math.min(minx, x); miny = Math.min(miny, y); maxx = Math.max(maxx, x); maxy = Math.max(maxy, y);
  }
  return [minx, miny, maxx, maxy];
}

/** What dropping a dragged room would do: swap with the room under the pointer, or why the spot is not allowed.
 * The server makes the final check; this only colours the preview. */
export function movePreview(rooms: { id: string; name: string; polygon: XY[]; valid: boolean }[], roomId: string, d: XY, drop: XY,
  plot: XY[], buildable: XY[] | null): { swapWith?: { id: string; name: string }; problem?: string } {
  const r = rooms.find((x) => x.id === roomId);
  if (!r) return {};
  const target = rooms.find((x) => x.id !== roomId && x.valid && pointInPolygon(drop, x.polygon));
  if (target) return { swapWith: { id: target.id, name: target.name } };
  const moved = r.polygon.map(([x, y]) => [x + d[0], y + d[1]] as XY);
  const inside = (poly: XY[]) => poly.length < 3 || moved.every((p) => pointInPolygon(p, poly) || poly.some((q, i) => distToSegment(p, q, poly[(i + 1) % poly.length]).d < 10));
  if (!inside(plot)) return { problem: "outside the plot" };
  if (buildable && !inside(buildable)) return { problem: "inside the setback" };
  const [a0, b0, a1, b1] = boundsOf(moved);
  const hit = rooms.find((x) => {
    if (x.id === roomId || !x.valid) return false;
    const [c0, e0, c1, e1] = boundsOf(x.polygon);
    return Math.min(a1, c1) - Math.max(a0, c0) > 50 && Math.min(b1, e1) - Math.max(b0, e0) > 50;
  });
  return hit ? { problem: `overlaps ${hit.name}` } : {};
}

/** A grid spacing (mm) that stays readable at the current zoom. */
export function gridStep(scale: number, units: "ft-in" | "m"): number {
  const steps = units === "ft-in" ? [76.2, 304.8, 1524, 3048] : [100, 500, 1000, 5000];
  return steps.find((s) => s * scale >= 14) ?? steps[steps.length - 1];
}
