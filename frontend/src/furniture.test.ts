import { describe, expect, it } from "vitest";
import { hasPlaced, placedFurniture } from "./house3d";
import type { DerivedRoom } from "./types";

describe("furniture the user placed", () => {
  it("is drawn turned as asked, a TV unit with its TV", () => {
    const [anchor] = placedFurniture([{ id: "FU1", kind: "sofa", position: [5000, 5000], rotation_deg: 90 }], 0, 0);
    expect(anchor.model).toBe("loungeSofa");
    expect(anchor.a[0]).toBeCloseTo(5000);  // turned 90°: its 2100 mm length runs along Y
    expect(Math.abs(anchor.b[1] - anchor.a[1])).toBeCloseTo(2100);
    const tv = placedFurniture([{ id: "FU2", kind: "tv_unit", position: [0, 0], rotation_deg: 0 }], 0, 0);
    expect(tv.filter((b) => b.model).map((b) => b.model)).toEqual(["cabinetTelevision", "televisionModern"]);
  });

  it("keeps automatic furniture out of a room holding the user's own", () => {
    const room = { clear_rings: [[[[0, 0], [4000, 0], [4000, 4000], [0, 4000]]]] } as unknown as DerivedRoom;
    expect(hasPlaced(room, [{ id: "FU1", kind: "chair", position: [2000, 2000], rotation_deg: 0 }])).toBe(true);
    expect(hasPlaced(room, [{ id: "FU1", kind: "chair", position: [9000, 2000], rotation_deg: 0 }])).toBe(false);
    expect(hasPlaced(room)).toBe(false);
  });
});
