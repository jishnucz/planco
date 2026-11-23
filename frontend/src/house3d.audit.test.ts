// Geometry audit of the 3D model of every gallery design: the things that look wrong in 3D, checked with numbers.
// Needs testing/fixtures/designs.json (python testing/scripts/export_designs.py); skipped without it.
import { describe, expect, it } from "vitest";
import { buildHouse, furnish } from "./house3d";
import type { Derived, Model, XY } from "./types";

// node's fs, loaded by name so the browser build's type check does not need node's types
const fs = (await import(/* @vite-ignore */ "node:" + "fs")) as { existsSync(p: URL): boolean; readFileSync(p: URL, enc: string): string };
const FIXTURE = new URL("../../testing/fixtures/designs.json", import.meta.url);
const designs: { id: string; model: Model; derived: Derived }[] = fs.existsSync(FIXTURE) ? JSON.parse(fs.readFileSync(FIXTURE, "utf8")) : [];

function inside(p: XY, ring: XY[]): boolean {
  let c = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j];
    if ((yi > p[1]) !== (yj > p[1]) && p[0] < ((xj - xi) * (p[1] - yi)) / (yj - yi) + xi) c = !c;
  }
  return c;
}
/** Is p within the footprint of a box (a-b centre line, thickness), with a margin. */
function onBox(p: XY, a: XY, b: XY, thickness: number, margin: number): boolean {
  const dx = b[0] - a[0], dy = b[1] - a[1], L = Math.hypot(dx, dy);
  if (L < 1) return Math.hypot(p[0] - a[0], p[1] - a[1]) <= thickness / 2 + margin;
  const t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L;
  const s = Math.abs(((p[0] - a[0]) * dy - (p[1] - a[1]) * dx) / L);
  return t >= -margin && t <= L + margin && s <= thickness / 2 + margin;
}

describe.skipIf(!designs.length)("3D audit of the gallery designs", () => {
  it("turning the furniture moves it to another wall (where a bedroom has more than one wall it fits on)", () => {
    const moved = designs.flatMap((d) => d.derived.floors.flatMap((fd) => fd.rooms.filter((q) => q.type === "bedroom" && q.valid).map((r) => {
      const lay = (turn: number) => JSON.stringify(furnish({ ...r, furniture_turn: turn }, fd.openings, 0, 3000, 0));
      return lay(1) !== lay(0);
    })));
    expect(moved.filter(Boolean).length).toBeGreaterThan(moved.length / 2);
  });

  for (const d of designs) {
    describe(d.id, () => {
      const g = buildHouse(d.model, d.derived);

      it("no pillar stands against a wall (the wall carries the beam there)", () => {
        for (const p of g.boxes.filter((b) => b.kind === "pillar")) {
          const c: XY = [(p.a[0] + p.b[0]) / 2, (p.a[1] + p.b[1]) / 2];
          const fd = d.derived.floors[p.floor];
          expect(fd.wall_rings.some((w) => inside(c, w[0])), `pillar at ${c} on floor ${p.floor}`).toBe(false);
        }
      });

      it("every handrail post stands on a step or landing", () => {
        const steps = g.boxes.filter((b) => b.kind === "step" || b.kind === "landing");
        for (const r of g.boxes.filter((b) => b.kind === "rail" && b.a[0] === b.b[0] && b.a[1] === b.b[1])) {
          const ok = steps.some((s) => s.floor === r.floor && Math.abs(s.z1 - r.z0) < 30 && onBox(r.a, s.a, s.b, s.thickness, 40));
          expect(ok, `post at ${r.a} height ${r.z0} floor ${r.floor}`).toBe(true);
        }
      });

      it("the entrance steps do not run into a pillar", () => {
        const pillars = g.boxes.filter((b) => b.kind === "pillar" && b.floor === 0);
        for (const s of g.boxes.filter((b) => b.kind === "step" && b.floor === 0 && b.z0 < 50)) {  // yard steps start at the ground
          for (const p of pillars) {
            const c: XY = [(p.a[0] + p.b[0]) / 2, (p.a[1] + p.b[1]) / 2];
            expect(onBox(c, s.a, s.b, s.thickness, -20), `pillar at ${c} stands on a step`).toBe(false);
          }
        }
      });

      it("the roof door has a doorway in the cabin wall", () => {
        const cab = d.derived.site.works?.roof.stair_cabin;
        if (!cab?.door || d.model.building.roof.kind !== "flat") return;
        const mid: XY = [(cab.door[0][0] + cab.door[1][0]) / 2, (cab.door[0][1] + cab.door[1][1]) / 2];
        const z = Math.max(...g.extrusions.filter((e) => e.kind === "roof-slab").map((e) => e.z0));
        const low = (g.extra ?? []).filter((e) => e.kind === "wall" && e.z0 <= z + 1);  // full-height wall pieces, not the piece over the door
        expect(low.some((e) => inside(mid, e.rings[0]))).toBe(false);
      });

      it("no terrace parapet runs across a door or window", () => {
        for (const fd of d.derived.floors) {
          const fi = d.derived.floors.indexOf(fd);
          for (const o of fd.openings.filter((x) => x.valid && x.start && x.end && x.inward && !x.other_room)) {
            // a point just outside the wall face, in front of the opening, where a parapet would block it
            const t = (o.thickness ?? 230) / 2 + 60;
            const mid: XY = [(o.start![0] + o.end![0]) / 2 - o.inward![0] * t, (o.start![1] + o.end![1]) / 2 - o.inward![1] * t];
            for (const p of g.extrusions.filter((e) => e.kind === "parapet" && e.floor === fi - 1)) {
              const hit = inside(mid, p.rings[0]) && !(p.rings[1] && inside(mid, p.rings[1]));
              expect(hit, `${d.id}: parapet through ${o.tag} on ${fd.name}`).toBe(false);
            }
          }
        }
      });

      it("a stair over the stair below has the same flights (one stack, full headroom)", () => {
        const fl = d.derived.floors;
        for (let i = 1; i < fl.length; i++) {
          for (const up of fl[i].rooms.filter((r) => r.stair)) {
            const below = fl[i - 1].rooms.find((q) => q.stair && q.clear_rings[0] && inside(up.label_pos, q.clear_rings[0][0]));
            if (!below) continue;
            expect(JSON.stringify(up.stair!.tread_lines.map((ln) => ln.map((q) => q.map(Math.round)))),
              `${d.id}: ${fl[i].name} stair does not continue the one below`).toBe(JSON.stringify(below.stair!.tread_lines.map((ln) => ln.map((q) => q.map(Math.round)))));
          }
        }
      });

      it("2 m headroom over every step: no stair above hangs into the flight below, no flight stands solid to the floor", () => {
        const treads = g.boxes.filter((b) => b.kind === "step" || b.kind === "landing");
        for (const s of treads) {
          const c: XY = [(s.a[0] + s.b[0]) / 2, (s.a[1] + s.b[1]) / 2];
          for (const o of treads.filter((o) => o !== s && o.z0 > s.z1 && onBox(c, o.a, o.b, o.thickness, -20))) {
            expect(o.z0 - s.z1, `${d.id}: step at ${c.map(Math.round)} (floor ${s.floor}) has ${Math.round(o.z0 - s.z1)} mm under the stair above`).toBeGreaterThanOrEqual(2000);
          }
        }
      });

      it("the water tank stands on a roof (the main roof or the stair cabin roof), not in the air", () => {
        const tank = d.derived.site.works?.roof.tank;
        const stand = g.boxes.find((b) => b.kind === "tank" && !b.round);
        if (!tank || !stand) return;
        const surfaces = [...g.extrusions, ...(g.extra ?? [])].filter((e) => e.kind === "roof-slab" && inside(tank.center, e.rings[0])).map((e) => e.z1);
        expect(surfaces.length, `${d.id}: no roof under the tank`).toBeGreaterThan(0);
        expect(Math.min(...surfaces.map((z) => Math.abs(stand.z0 - z))), `${d.id}: tank stand not on the roof it is over`).toBeLessThan(5);
        if (tank.on_cabin) expect(stand.z0).toBe(Math.max(...surfaces));  // the highest point
      });

      it("fans and ceiling lights hang just under a ceiling", () => {
        for (const b of g.boxes.filter((x) => x.kind === "fan" || x.kind === "light")) {
          const fl = d.model.building.floors[b.floor];
          const ceiling = (b.floor === 0 ? 0 : fl.elevation) + Math.min(d.model.building.walls.height, fl.floor_height);
          expect(b.z1 - ceiling).toBeLessThan(800);  // relative to the floor level, below the plinth offset
        }
      });
    });
  }
});
