import { describe, expect, it } from "vitest";
import { sunDir } from "./house3d";

// Kerala, about 10 degrees north: the noon sun is a little north in June and well south in December
describe("sun direction", () => {
  it("follows the seasons and the day", () => {
    const [, juneN, juneUp] = sunDir(10, 6, 12, 0);
    expect(juneN).toBeGreaterThan(0);
    expect(juneUp).toBeGreaterThan(0.95);
    const [, decN, decUp] = sunDir(10, 12, 12, 0);
    expect(decN).toBeLessThan(-0.5);
    expect(decUp).toBeGreaterThan(0.6);
    expect(sunDir(10, 3, 9, 0)[0]).toBeGreaterThan(0.6);   // morning: east
    expect(sunDir(10, 3, 16, 0)[0]).toBeLessThan(-0.8);    // afternoon: west
    expect(sunDir(10, 3, 5, 0)[2]).toBeLessThan(0);        // before sunrise: below the horizon
  });

  it("turns with the plan's north arrow", () => {
    // north drawn pointing to the sheet's right: the December noon sun (south) is on the sheet's left
    const [x, y] = sunDir(10, 12, 12, 90);
    expect(x).toBeLessThan(-0.5);
    expect(Math.abs(y)).toBeLessThan(1e-9);
    const v = sunDir(10, 7, 15, 37);
    expect(Math.hypot(...v)).toBeCloseTo(1, 9);
  });
});
