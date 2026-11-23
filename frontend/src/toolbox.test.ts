import { describe, expect, it } from "vitest";
import { area, concrete, dailyNeed, ftInToM, masonry, mToFtIn, paint, plaster, schedule, steelKg, tankLitres, tiles } from "./toolbox";

describe("contractor's toolbox", () => {
  it("converts feet, metres and cents", () => {
    expect(ftInToM(10)).toBeCloseTo(3.048);
    expect(ftInToM(9, 6)).toBeCloseTo(2.8956);
    expect(mToFtIn(2.94)).toEqual([9, 7.5]);  // 2.94 m = 9 ft 7.75 in -> 9'-7½" to the nearest half inch
    const a = area(40.4686);                // one cent
    expect(a.cents).toBeCloseTo(1, 2);
    expect(a.sqft).toBeCloseTo(435.6, 0);
  });

  it("concrete M20: about 8 bags of cement per cubic metre", () => {
    const c = concrete(1, "M20");
    expect(c.bags).toBeCloseTo(8.06, 1);
    expect(c.sandM3).toBeCloseTo(0.42, 2);
    expect(c.aggregateM3).toBeCloseTo(0.84, 2);
  });

  it("bricks: about 500 standard bricks per cubic metre of wall", () => {
    const m = masonry(1, 1, 1, [190, 90, 90]);
    expect(m.units).toBeGreaterThan(480);
    expect(m.units).toBeLessThan(560);
  });

  it("plaster, paint, steel, tiles and water", () => {
    expect(plaster(100, 12, [1, 4]).bags).toBeGreaterThan(9);
    expect(paint(100, 2, 10)).toBe(20);
    expect(steelKg(12, 12)).toBeCloseTo(10.67, 1);  // a 12 m length of 12 mm bar
    expect(tiles(10, [600, 600], 5).tiles).toBe(30);
    expect(tankLitres(1, 1, 1)).toBe(1000);
    expect(dailyNeed(5)).toBe(675);
  });
});

describe("building schedule", () => {
  it("about 8 to 11 months for a 1500 sq ft single-storey house; a second floor adds walls and a slab", () => {
    const one = schedule(1500, 1, new Date(2027, 0, 4));
    expect(one.weeks).toBeGreaterThan(32);
    expect(one.weeks).toBeLessThan(48);
    const two = schedule(2000, 2, new Date(2027, 0, 4));
    expect(two.rows.filter((r) => r.key === "slab")).toHaveLength(2);
    expect(two.rows.every((r, i) => i === 0 || r.from.getTime() === two.rows[i - 1].to.getTime())).toBe(true);
  });

  it("marks wet-weather stages that fall in the monsoon", () => {
    const s = schedule(1000, 1, new Date(2027, 4, 1));  // starting in May: the foundation runs into June
    expect(s.rows.find((r) => r.key === "foundation")?.monsoon).toBe(true);
    expect(s.rows.find((r) => r.key === "setout")?.monsoon).toBe(false);
  });
});
