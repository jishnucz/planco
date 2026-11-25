import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { shapeFrom } from "./components/House3D";
import type { XY } from "./types";

// A parapet is a footprint ring with its inner ring as a hole (the inner ring runs the same way round, from shrink()).
// Its inner faces must face the roof, else the far parapet is invisible from the roof side (seen in the 3D view).
const square = (s: number, cw: boolean): XY[] => {
  const r: XY[] = [[-s, -s], [s, -s], [s, s], [-s, s], [-s, -s]];
  return cw ? [...r].reverse() : r;
};

describe("parapet faces", () => {
  for (const cw of [true, false]) {
    it(`the inner faces of a ${cw ? "clockwise" : "counter-clockwise"} parapet face the roof`, () => {
      const g = new THREE.ExtrudeGeometry(shapeFrom([square(5000, cw), square(4885, cw)]), { depth: 1, bevelEnabled: false });
      const pos = g.getAttribute("position"), nor = g.getAttribute("normal");
      let inner = 0, wrong = 0;
      for (let i = 0; i < pos.count; i++) {
        const x = pos.getX(i), y = pos.getY(i), nx = nor.getX(i), ny = nor.getY(i);
        if (Math.abs(nor.getZ(i)) > 0.5 || Math.max(Math.abs(x), Math.abs(y)) > 4.9) continue;  // the inner side faces only
        inner++;
        if (nx * x + ny * y > 0) wrong++;  // pointing away from the roof's centre, into the wall
      }
      expect(inner).toBeGreaterThan(0);
      expect(wrong).toBe(0);
    });
  }
});
