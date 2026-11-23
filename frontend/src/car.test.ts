import { describe, expect, it } from "vitest";
import { furnish } from "./house3d";

// a 3 x 5.5 m car porch, deep along y (the road at the bottom, S, or the top, N)
const porch = { id: "P", name: "Car porch", type: "car_porch", valid: true, clear_rings: [[[[0, 0], [3000, 0], [3000, 5500], [0, 5500], [0, 0]]]] } as never;
const car = (road: "S" | "N" | "E") => furnish(porch, [], 0, 3000, 0, [], road).find((b) => b.kind === "car" && !b.part);

describe("the car in the porch", () => {
  it("faces the road, so it drives out forwards", () => {
    expect(car("S")?.face).toEqual([0, -1]);
    expect(car("N")?.face).toEqual([0, 1]);
  });
  it("keeps along the porch when the road runs alongside", () => {
    expect(car("E")?.face).toEqual([0, 1]);
  });
});
