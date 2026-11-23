import { describe, expect, it } from "vitest";
import { mepCounts, mepLayout } from "./mep";
import type { Derived } from "./types";

const fs = (await import(/* @vite-ignore */ "node:" + "fs")) as { existsSync(p: URL): boolean; readFileSync(p: URL, enc: string): string };
const FIXTURE = new URL("../../testing/fixtures/designs.json", import.meta.url);
const designs: { id: string; derived: Derived }[] = fs.existsSync(FIXTURE) ? JSON.parse(fs.readFileSync(FIXTURE, "utf8")) : [];

describe.skipIf(!designs.length)("wiring and plumbing points", () => {
  for (const d of designs) {
    it(`${d.id}: one main board, toilets fitted, every point inside the house`, () => {
      const items = d.derived.site.services?.items ?? [];
      d.derived.floors.forEach((fd, i) => {
        const { points, drains } = mepLayout(fd, items, i === 0);
        const n = new Map(mepCounts(points));
        expect(n.get("DB") ?? 0).toBe(i === 0 ? 1 : 0);
        const baths = fd.rooms.filter((r) => r.valid && r.type === "bath").length;
        expect(n.get("WC") ?? 0).toBe(baths);
        const inHouse = (p: number[]) => fd.rooms.some((r) => {
          const ring = r.clear_rings[0]?.[0] ?? [];
          const xs = ring.map((q) => q[0]), ys = ring.map((q) => q[1]);
          return p[0] >= Math.min(...xs) - 400 && p[0] <= Math.max(...xs) + 400 && p[1] >= Math.min(...ys) - 400 && p[1] <= Math.max(...ys) + 400;
        });
        for (const p of points) expect(inHouse(p.at), `${p.kind} at ${p.at}`).toBe(true);
        if (i > 0) expect(drains).toEqual([]);
      });
    });
  }
});
