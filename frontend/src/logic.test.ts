import { describe, expect, it } from "vitest";
import { formatArea, formatLength, parseLength, snap } from "./units";
import { distToSegment, edgeSide, fit, movePreview, nearestEdge, pointInPolygon, toScreen, toWorld, zoomAt } from "./view";

describe("units", () => {
  it("formats feet-inches and metres like the backend", () => {
    expect(formatLength(3657.6, "ft-in")).toBe(`12'-0"`);
    expect(formatLength(3810, "ft-in")).toBe(`12'-6"`);
    expect(formatLength(3600, "m")).toBe("3.60");
    expect(formatArea(10_000_000, "m")).toBe("10.00 m²");
    expect(formatArea(10_000_000, "ft-in")).toBe("107.6 sq ft");
  });
  it("parses lengths in several notations", () => {
    expect(parseLength(`12'6"`, "m")).toBeCloseTo(3810);
    expect(parseLength("12 ft 6 in", "m")).toBeCloseTo(3810);
    expect(parseLength("3.6 m", "ft-in")).toBeCloseTo(3600);
    expect(parseLength("12", "ft-in")).toBeCloseTo(3657.6);
    expect(parseLength("3.5", "m")).toBeCloseTo(3500);
    expect(() => parseLength("abc", "m")).toThrow();
  });
  it("snaps to the module", () => {
    expect(snap(1234, 50)).toBe(1250);
  });
});

describe("view transforms", () => {
  const v = { cx: 5000, cy: 5000, scale: 0.1, width: 800, height: 600 };
  it("round-trips screen and world coordinates with Y flipped", () => {
    const [sx, sy] = toScreen(v, 6000, 7000);
    expect(sx).toBeCloseTo(500);
    expect(sy).toBeCloseTo(100);
    const [wx, wy] = toWorld(v, sx, sy);
    expect(wx).toBeCloseTo(6000);
    expect(wy).toBeCloseTo(7000);
  });
  it("zooms about the cursor", () => {
    const before = toWorld(v, 200, 150);
    const z = zoomAt(v, 200, 150, 2);
    const after = toWorld(z, 200, 150);
    expect(after[0]).toBeCloseTo(before[0]);
    expect(after[1]).toBeCloseTo(before[1]);
  });
  it("fits bounds", () => {
    const f = fit(v, [0, 0, 10000, 20000], 50);
    expect(f.cx).toBe(5000);
    expect(f.scale).toBeCloseTo(500 / 20000);
  });
});

describe("hit testing", () => {
  const sq: [number, number][] = [[0, 0], [1000, 0], [1000, 1000], [0, 1000]];
  it("point in polygon", () => {
    expect(pointInPolygon([500, 500], sq)).toBe(true);
    expect(pointInPolygon([1500, 500], sq)).toBe(false);
  });
  it("nearest edge and side", () => {
    const e = nearestEdge([990, 400], sq);
    expect(e.edge).toBe(1);
    expect(e.along).toBeCloseTo(400);
    expect(edgeSide(sq[1], sq[2])).toBe("E");
    expect(distToSegment([500, 100], [0, 0], [1000, 0]).d).toBeCloseTo(100);
  });
});

describe("dragging a room", () => {
  const sq = (x: number, y: number, w: number, d: number): [number, number][] => [[x, y], [x + w, y], [x + w, y + d], [x, y + d]];
  const rooms = [{ id: "A", name: "Kitchen", polygon: sq(0, 0, 3000, 3000), valid: true }, { id: "B", name: "Dining", polygon: sq(3000, 0, 3000, 3000), valid: true }];
  const plot = sq(-2000, -2000, 12000, 9000);
  it("swaps when dropped on another room, refuses overlaps and the plot edge", () => {
    expect(movePreview(rooms, "A", [3000, 0], [4500, 1500], plot, null).swapWith?.id).toBe("B");
    expect(movePreview(rooms, "A", [1500, 1500], [3500, 3200], plot, null).problem).toBe("overlaps Dining");
    expect(movePreview(rooms, "A", [-3000, 0], [-1500, 1500], plot, null).problem).toBe("outside the plot");
    expect(movePreview(rooms, "A", [0, 3000], [1500, 4500], plot, null)).toEqual({});
    expect(movePreview(rooms, "A", [0, 3000], [1500, 4500], plot, sq(0, 0, 6000, 5000)).problem).toBe("inside the setback");
  });
});
