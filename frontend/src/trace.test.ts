import { describe, expect, it } from "vitest";
import { scaleFrom, snapTo, toMetres, tracedReading, unsized, type TracedRoom } from "./trace";

const room = (o: Partial<TracedRoom>): TracedRoom => ({ id: 1, name: "Kitchen", type: "kitchen", x0: 100, y0: 100, x1: 400, y1: 550, a: "", b: "", ...o });

describe("tracing a drawing", () => {
  it("reads typed lengths in the chosen unit", () => {
    expect(toMetres("294", "cm")).toBeCloseTo(2.94);
    expect(toMetres("9,78", "m")).toBeCloseTo(9.78);
    expect(toMetres("10", "ft")).toBeCloseTo(3.048);
    expect(toMetres("", "m")).toBeNull();
    expect(toMetres("-3", "m")).toBeNull();
  });

  it("snaps to the nearest edge within the tolerance only", () => {
    expect(snapTo(103, [100, 105], 6)).toBe(105);
    expect(snapTo(120, [100], 6)).toBe(120);
  });

  it("gets the scale from a line along a written measurement", () => {
    expect(scaleFrom([[0, 0], [978, 0]], "9.78", "m")).toBeCloseTo(0.01);
    expect(scaleFrom([[0, 0]], "9.78", "m")).toBeNull();
  });

  it("puts the longer typed size along the longer side of the box", () => {
    const r = tracedReading([room({ a: "438", b: "294" })], 1000, 1000, "cm", null, 0.115);
    expect(r.rooms[0].width_m).toBeCloseTo(2.94);  // the box is taller than wide
    expect(r.rooms[0].length_m).toBeCloseTo(4.38);
    expect(r.rooms[0].box).toEqual([100, 100, 550, 400]);
    expect(r.rooms[0].as_written).toBe("438 x 294 cm");
  });

  it("measures untyped rooms with the scale, less one wall, and gives the overall size", () => {
    const r = tracedReading([room({})], 1000, 1000, "m", 0.01, 0.115);
    expect(r.rooms[0].width_m).toBeCloseTo(3 - 0.115);
    expect(r.rooms[0].length_m).toBeCloseTo(4.5 - 0.115);
    expect(r.house.width_m).toBeCloseTo(3);
    expect(r.house.depth_m).toBeCloseTo(4.5);
  });

  it("lists rooms that cannot be sized", () => {
    expect(unsized([room({}), room({ id: 2, a: "3", b: "4" })], "m", null).map((r) => r.id)).toEqual([1]);
    expect(unsized([room({})], "m", 0.01)).toEqual([]);
  });
});
