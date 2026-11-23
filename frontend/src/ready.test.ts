import { describe, expect, it } from "vitest";
import { readiness } from "./components/PanchayatReady";
import type { Analysis, Model } from "./types";

const t = (k: string) => k;  // keys stand in for the text
const model = (o: Record<string, unknown> = {}): Model => ({
  plot: { boundary: [{ x: 0, y: 0 }, { x: 1, y: 0 }, { x: 1, y: 1 }], road_side: "S", road_width_m: 4, services: [], local_body_name: "", village: "", survey_number: "", ...((o.plot as object) ?? {}) },
  project: { applicant_name: "", applicant_address: "", designer_name: "", designer_registration: "", rule_checks: true, specification: {}, ...((o.project as object) ?? {}) },
  building: { floors: [{ rooms: [{}] }] },
} as unknown as Model);
const analysis = (o: Record<string, unknown> = {}): Analysis => ({
  issues: [], rules: { results: [] }, derived: { totals: { builtup: 90e6 }, plot: { area: 200e6 } }, ...o,
} as unknown as Analysis);
const by = (m: Model, a = analysis()) => Object.fromEntries(readiness(m, a, null, t as never).map((i) => [i.key, i]));

describe("ready for the Panchayat", () => {
  it("asks for the owner, the land details, the septic tank and an engineer", () => {
    const r = by(model());
    expect(r.owner.status).toBe("todo");
    expect(r.land.status).toBe("todo");
    expect(r.tank.status).toBe("todo");
    expect(r.engineer.status).toBe("ask");
    expect(r.plot.status).toBe("ok");
  });

  it("is ready when everything is entered", () => {
    const r = by(model({
      plot: { local_body_name: "Mala", village: "Mala", survey_number: "12/3", services: [{ kind: "septic_tank" }, { kind: "soak_pit" }] },
      project: { applicant_name: "Raghavan", applicant_address: "Mala", designer_name: "Er. Anil", designer_registration: "KL-1" },
    }));
    expect(Object.values(r).filter((i) => i.status === "todo")).toEqual([]);
    expect(r.engineer.status).toBe("ok");
  });

  it("names the rules that failed and the plan's errors", () => {
    const r = by(model(), analysis({ issues: [{ severity: "error", code: "room_unreachable" }, { severity: "error", code: "plot_missing" }],
      rules: { results: [{ status: "fail", title: "Rear yard" }] } }));
    expect(r.house.status).toBe("todo");
    expect(r.rules.status).toBe("todo");
    expect(r.rules.text).toBe("rRulesTodo");
  });

  it("asks for a recharge pit, and a storage tank above 300 m² (KPBR rule 76, 2025)", () => {
    expect(by(model()).rain.text).toBe("rRainPit");
    expect(by(model({ plot: { services: [{ kind: "rainwater_pit" }] } })).rain.status).toBe("ok");
    expect(by(model(), analysis({ derived: { totals: { builtup: 320e6, ground_coverage: 160e6 }, plot: { area: 400e6 } } })).rain.text).toBe("rRainTank");
  });
});
