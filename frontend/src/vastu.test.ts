import { describe, expect, it } from "vitest";
import type { Derived } from "./types";
import { vastu } from "./vastu";

// a 9 x 9 m house cut into the nine Vastu parts (3 m each), sheet up = north unless turned
const room = (id: string, name: string, type: string, x0: number, y0: number) => ({
  id, name, type, clear_area: 9e6, polygon: [[x0, y0], [x0 + 3000, y0], [x0 + 3000, y0 + 3000], [x0, y0 + 3000]],
});
const house = {
  floors: [{
    name: "Ground Floor", footprint_rings: [[[[0, 0], [9000, 0], [9000, 9000], [0, 9000]]]],
    rooms: [room("k", "Kitchen", "kitchen", 6000, 0), room("m", "Master bedroom", "bedroom", 0, 0), room("t", "Toilet", "bath", 6000, 6000),
      room("l", "Living", "living", 3000, 6000), room("s", "Staircase", "staircase", 3000, 3000)],
    openings: [{ id: "d", kind: "door", room_id: "l", other_room: null, start: [4000, 9000], end: [5000, 9000] }],
  }],
} as unknown as Derived;

describe("vastu", () => {
  it("reads each room by the part of the house it is in", () => {
    const r = vastu(house, 0);
    const by = Object.fromEntries(r.items.map((i) => [i.what, [i.zone, i.verdict]]));
    expect(by).toEqual({
      Kitchen: ["SE", "good"], "Master bedroom": ["SW", "good"], Toilet: ["NE", "avoid"], Living: ["N", "good"],
      Staircase: ["C", "avoid"], "Main entrance": ["N", "good"],
    });
    expect([r.good, r.avoid]).toEqual([4, 2]);
  });

  it("follows the north arrow: with north pointing down the sheet, the bottom-left room is in the north-east", () => {
    const by = Object.fromEntries(vastu(house, 180).items.map((i) => [i.what, [i.zone, i.verdict]]));
    expect(by["Master bedroom"]).toEqual(["NE", "avoid"]);
    expect(by.Kitchen).toEqual(["NW", "ok"]);
    expect(by["Main entrance"]).toEqual(["S", "ok"]);
  });
});
