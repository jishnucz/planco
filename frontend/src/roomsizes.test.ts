import { describe, expect, it } from "vitest";
import { roomSizes } from "./roomsizes";
import type { Derived } from "./types";

// clear areas in m²; one floor
const room = (id: string, type: string, m2: number) => ({ id, name: id, type, valid: true, clear_area: m2 * 1e6 });
const house = (rooms: ReturnType<typeof room>[]) => ({ floors: [{ name: "Ground Floor", rooms }] }) as unknown as Derived;

describe("room sizes against real homes (ResPlan)", () => {
  it("a 3-bedroom home with about 100 m² of rooms: usual rooms pass, a 9 m² bedroom and a 2 m² bath are small", () => {
    const r = roomSizes(house([
      room("Living", "living", 22), room("Dining", "dining", 12), room("Kitchen", "kitchen", 8.5),
      room("Bed 1", "bedroom", 16), room("Bed 2", "bedroom", 15), room("Bed 3", "bedroom", 9),
      room("Bath 1", "bath", 4), room("Bath 2", "bath", 2), room("Sit-out", "sitout", 10), room("Stair", "staircase", 9),
    ]));
    expect(Math.round(r.house)).toBe(98);  // the sit-out is left out, as in the data
    const by = Object.fromEntries(r.items.map((i) => [i.id, i.verdict]));
    expect(by).toEqual({ shared: "usual", Kitchen: "usual", "Bed 1": "usual", "Bed 2": "usual", "Bed 3": "small", "Bath 1": "usual", "Bath 2": "small" });
    const bed = r.items.find((i) => i.id === "Bed 1")!;
    expect(bed.lo).toBeGreaterThan(12);  // the trained range for this home: 12.9-19.4 m²
    expect(bed.hi).toBeLessThan(20);
  });

  it("an oversized kitchen is larger than usual, and an empty plan says nothing", () => {
    const r = roomSizes(house([room("Living", "living", 30), room("Kitchen", "kitchen", 30), room("Bed", "bedroom", 14), room("Bath", "bath", 4)]));
    expect(r.items.find((i) => i.id === "Kitchen")!.verdict).toBe("large");
    expect(roomSizes(house([])).items).toEqual([]);
  });
});
