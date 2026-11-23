import { useEffect, useState } from "react";
import { api, downloadArtifact } from "../api";
import { useLang } from "../i18n";
import type { Model, PanchayatEstimate } from "../types";

const money = (n: number) => `₹${n.toLocaleString("en-IN", { maximumFractionDigits: 0 })}`;

/** Easy mode: the plinth-area estimate the Panchayat form asks for, with the permit fee and cess. Priced only with a rate the user picks. */
export function EstimateCard({ projectId, revision, model, busy, onSave, flash }: {
  projectId: string; revision: number; model: Model; busy: boolean; onSave: (m: Model) => Promise<unknown>; flash: (t: string, err?: boolean) => void;
}) {
  const [, , t] = useLang();
  const [e, setE] = useState<PanchayatEstimate | null>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => { if (open) api.quantities(projectId).then((q) => setE(q.panchayat ?? null)).catch((x) => flash(x.message, true)); }, [open, projectId, revision]);  // eslint-disable-line react-hooks/exhaustive-deps
  const rate = model.building.estimate.plinth_rate_sqft ?? null;
  const setRate = (v: number | null) => {
    if (v !== null && (!Number.isFinite(v) || v <= 0 || v > 100000)) { flash(t("costBadRate"), true); return; }
    if (v === rate) return;
    const m = structuredClone(model);
    m.building.estimate.plinth_rate_sqft = v;
    void onSave(m);
  };
  return (
    <details className="card flat col cost-card" open={open} onToggle={(ev) => setOpen((ev.target as HTMLDetailsElement).open)} data-testid="estimate-card" id="estimate-card">
      <summary><strong>{t("estTitle")}</strong> <span className="tiny muted">{t("estSub")}</span></summary>
      {open && !e && <div className="thinking"><i /><i /><i /> {t("costCalc")}</div>}
      {e && (
        <>
          <table className="data cost-table">
            <thead><tr><th /><th>{t("estArea")}</th><th>{t("estCarpet")}</th></tr></thead>
            <tbody>{e.floors.map((f) => <tr key={f.floor}><td>{f.floor}</td><td className="mono">{f.plinth_m2} m²</td><td className="mono">{f.carpet_m2} m²</td></tr>)}</tbody>
            <tfoot><tr><th>Total</th><th className="mono" colSpan={2}>{e.builtup_m2} m² ({e.builtup_sqft.toLocaleString("en-IN")} sq ft)</th></tr></tfoot>
          </table>
          {model.plot.local_body_type !== "municipality" && model.plot.local_body_type !== "corporation" && (
            <label className="field small">{t("estCategory")}
              <select className="input" value={model.plot.panchayat_category ?? ""} disabled={busy}
                onChange={(ev) => { const m = structuredClone(model); m.plot.panchayat_category = (ev.target.value || null) as "I" | "II" | null; void onSave(m); }}>
                <option value="">{t("estCatUnknown")}</option><option value="I">Category I</option><option value="II">Category II</option>
              </select></label>
          )}
          <div className="small"><strong>{t("estPick")}</strong></div>
          <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
            {(["basic", "standard", "premium"] as const).map((k) => (
              <button key={k} className="btn sm" aria-pressed={rate === e.presets[k]} disabled={busy} onClick={() => setRate(e.presets[k])}>
                {t(k === "basic" ? "estBasic" : k === "standard" ? "estStandard" : "estPremium")} {money(e.presets[k])}/sq ft
              </button>
            ))}
            <input className="input mono cost-rate" type="number" min={1} step="any" inputMode="decimal" aria-label={t("estOwn")} placeholder={t("estOwn")}
              key={`own-${rate ?? ""}`} defaultValue={rate ?? ""} disabled={busy}
              onBlur={(ev) => setRate(ev.target.value.trim() ? Number(ev.target.value) : null)} onKeyDown={(ev) => { if (ev.key === "Enter") (ev.target as HTMLInputElement).blur(); }} />
          </div>
          {e.cost == null ? <p className="small muted">{t("estNone")}</p> : (
            <>
              <div className="tb-out"><strong data-testid="estimate-cost">{money(e.cost)}</strong> <span className="small muted">{t("estCost")} · {e.builtup_sqft.toLocaleString("en-IN")} sq ft × {money(e.rate_sqft ?? 0)}</span></div>
              <table className="data cost-table">
                <thead><tr><th>{t("estStage")}</th><th>%</th><th /></tr></thead>
                <tbody>{e.stages.map((s) => <tr key={s.item}><td className="small">{s.item}</td><td className="mono">{s.pct}</td><td className="mono">{s.amount == null ? "-" : money(s.amount)}</td></tr>)}</tbody>
              </table>
            </>
          )}
          <table className="data cost-table">
            <tbody>
              <tr><td>{t("estFee")}{e.permit_fee.exempt ? ` · ${t("estExempt")}` : e.permit_fee.applies ? ` · ${e.builtup_m2} m² × ₹${e.permit_fee.rate_per_m2}` : ""}</td>
                <td className="mono" data-testid="permit-fee">{e.permit_fee.applies ? money(e.permit_fee.amount) : "-"}</td></tr>
              {e.permit_fee.applies && <tr><td>{t("estAppFee")}</td><td className="mono">{money(e.permit_fee.application_fee)}</td></tr>}
              <tr><td>{t("estCess")} ({e.cess.pct} %)</td><td className="mono">{e.cost == null ? "-" : e.cess.applies ? money(e.cess.amount) : t("estExempt")}</td></tr>
            </tbody>
          </table>
          <p className="tiny muted" style={{ margin: 0 }}>{e.permit_fee.note} {e.cess.note} {e.note}</p>
          <div><button className="btn" disabled={busy || e.cost == null} onClick={async () => {
            try { await downloadArtifact(await api.exportFile(projectId, "estimate")); } catch (x) { flash((x as Error).message, true); }
          }}>{t("estPdf")}</button></div>
        </>
      )}
    </details>
  );
}
