import { useEffect, useState } from "react";
import { api, type Profile } from "../api";
import type { Key } from "../i18n";
import type { Analysis, Model } from "../types";

export type FixTarget = "step1" | "step2" | "step3" | "details" | "profile" | "rules" | "estimate";
type Status = "ok" | "todo" | "ask";
export interface ReadyItem { key: string; status: Status; title: string; text: string; fix?: FixTarget }

const fill = (s: string, v: Record<string, string | number>) => s.replace(/\{(\w+)\}/g, (_, k) => String(v[k] ?? ""));

/** What the Panchayat engineer (AE) looks at, item by item, from the plan as it is now. Nothing here changes the plan. */
export function readiness(model: Model, analysis: Analysis, profile: Profile | null, t: (k: Key) => string): ReadyItem[] {
  const p = model.plot, pr = model.project;
  const out: ReadyItem[] = [];
  const hasPlot = p.boundary.length >= 3 && !!p.road_side;
  out.push({ key: "plot", title: t("rPlot"), fix: "step1",
    ...(hasPlot ? (p.road_width_m ? { status: "ok", text: "" } : { status: "todo", text: t("rRoadW") }) : { status: "todo", text: t("rPlotTodo") }) });
  const errors = analysis.issues.filter((i) => i.severity === "error" && i.code !== "plot_missing").length;
  const hasHouse = model.building.floors.some((f) => f.rooms.length > 0);
  out.push({ key: "house", title: t("rHouse"), fix: "step3", status: hasHouse && !errors ? "ok" : "todo",
    text: !hasHouse ? t("rHouseNone") : errors ? fill(t("rHouseTodo"), { n: errors }) : "" });
  out.push({ key: "owner", title: t("rOwner"), fix: "details", status: pr.applicant_name.trim() && pr.applicant_address.trim() ? "ok" : "todo",
    text: pr.applicant_name.trim() && pr.applicant_address.trim() ? pr.applicant_name : fill(t("rMissing"), { x: [!pr.applicant_name.trim() && t("applicant"), !pr.applicant_address.trim() && t("applicantAddress")].filter(Boolean).join(", ") }) });
  const land = ([["local_body_name", "lbName"], ["village", "village"], ["survey_number", "surveyNo"]] as const).filter(([k]) => !String(p[k] ?? "").trim());
  out.push({ key: "land", title: t("rLand"), fix: "details", status: land.length ? "todo" : "ok",
    text: land.length ? fill(t("rMissing"), { x: land.map(([, l]) => t(l)).join(", ") }) : [p.local_body_name, p.village, p.survey_number].join(" · ") });
  const kinds = new Set((p.services ?? []).map((s) => s.kind));
  out.push({ key: "tank", title: t("rTank"), fix: "step2", status: kinds.has("septic_tank") && kinds.has("soak_pit") ? "ok" : "todo",
    text: kinds.has("septic_tank") && kinds.has("soak_pit") ? "" : t("rTankTodo") });
  if (pr.rule_checks === false) {
    out.push({ key: "rules", title: t("rRules"), fix: "rules", status: "ask", text: t("rRulesOff") });
  } else {
    const failed = analysis.rules.results.filter((r) => r.status === "fail");
    out.push({ key: "rules", title: t("rRules"), fix: "step3", status: failed.length ? "todo" : "ok",
      text: failed.length ? fill(t("rRulesTodo"), { x: failed.map((r) => r.title).join("; ") }) : t("rRulesOk") });
  }
  const signer = pr.designer_name ? { name: pr.designer_name, no: pr.designer_registration }
    : profile && (profile.role === "engineer" || profile.role === "licensee") && profile.licence_no ? { name: profile.name, no: profile.licence_no } : null;
  out.push({ key: "engineer", title: t("rEngineer"), fix: "profile", status: signer ? "ok" : "ask",
    text: signer ? fill(t("rEngineerOk"), { name: signer.name, no: signer.no || "-" }) : t("rEngineerAsk") });
  const rate = model.building.estimate?.plinth_rate_sqft;
  out.push({ key: "estimate", title: t("rEstimate"), fix: "estimate", status: rate ? "ok" : "ask", text: rate ? fill(t("rEstimateOk"), { r: rate }) : t("rEstimateAsk") });
  const filled = Object.values(pr.specification ?? {}).filter((v) => v.trim()).length;
  out.push({ key: "spec", title: t("rSpec"), fix: "details", status: filled >= 6 ? "ok" : "ask", text: filled >= 6 ? "" : fill(t("rSpecAsk"), { n: filled }) });
  const floorArea = analysis.derived.totals.builtup / 1e6;
  // KPBR 2019 rule 76 as amended on 29.10.2025: a recharge pit for every new building; a storage tank (25 L per m² of covered
  // area) only above 300 m² built-up
  const hasPit = (p.services ?? []).some((s) => s.kind === "rainwater_pit");
  const tank = floorArea > 300 ? Math.round(((analysis.derived.totals.ground_coverage ?? 0) / 1e6) * 25) : 0;
  out.push({ key: "rain", title: t("rRain"), fix: "step2", status: hasPit && !tank ? "ok" : "ask",
    text: tank ? fill(t("rRainTank"), { l: tank.toLocaleString("en-IN") }) : hasPit ? t("rRainOk") : t("rRainPit") });
  return out;
}

const ICON: Record<Status, string> = { ok: "✓", todo: "!", ask: "?" };

/** Step 4: "Ready for the Panchayat?" - the checklist, then the one download the owner needs, then the papers to keep ready. */
export function PanchayatReady({ model, analysis, busy, t, onFix, onDownload, children }: {
  model: Model; analysis: Analysis; busy: boolean; t: (k: Key) => string; onFix: (f: FixTarget) => void; onDownload: () => void; children?: React.ReactNode;
}) {
  const [profile, setProfile] = useState<Profile | null>(null);
  useEffect(() => { api.profile().then(setProfile).catch(() => undefined); }, []);
  const items = readiness(model, analysis, profile, t);
  const todo = items.filter((i) => i.status === "todo").length;
  const hasHouse = model.building.floors.some((f) => f.rooms.length > 0);
  return (
    <section className="card flat col ready-card" data-testid="ready" aria-labelledby="ready-h">
      <h3 id="ready-h" className="ready-title">{t("ready")}</h3>
      <p className={"small ready-sum " + (todo ? "todo" : "ok")} role="status">{todo ? fill(t("readyTodo"), { n: todo }) : t("readyAll")}</p>
      <ol className="ready-list">
        {items.map((i) => (
          <li key={i.key} className={`ready-item ${i.status}`} data-testid={`ready-${i.key}`}>
            <span className="ready-icon" aria-hidden>{ICON[i.status]}</span>
            <div className="col grow" style={{ gap: 2 }}>
              <strong className="small">{i.title}<span className="sr-only">: {t(i.status === "ok" ? "srDone" : i.status === "todo" ? "srTodo" : "srAsk")}</span></strong>
              {i.text && <span className="small muted">{i.text}</span>}
            </div>
            {i.status !== "ok" && i.fix && <button className="btn sm" onClick={() => onFix(i.fix!)}>{t("fixThis")}</button>}
          </li>
        ))}
      </ol>
      {children}
      <button className="btn primary easy-big ready-download" disabled={busy || !hasHouse} onClick={onDownload}>{t("pdf")}</button>
      {todo > 0 && hasHouse && <p className="tiny muted" style={{ margin: 0 }}>{t("draftNote")}</p>}
      <details className="small">
        <summary><strong>{t("papers")}</strong></summary>
        <ul className="ready-papers">{(["paper1", "paper2", "paper3", "paper4", "paper5"] as const).map((k) => <li key={k}>{t(k)}</li>)}</ul>
        <p className="tiny muted" style={{ margin: 0 }}>{t("papersNote")}</p>
      </details>
    </section>
  );
}
