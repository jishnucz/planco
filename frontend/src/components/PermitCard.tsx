import { useEffect, useState } from "react";
import { api, downloadArtifact } from "../api";
import { useLang } from "../i18n";
import type { Model, PermitRecord, PermitStatus } from "../types";

const money = (n: number) => `₹${n.toLocaleString("en-IN", { maximumFractionDigits: 0 })}`;
// the card's own words, English and Malayalam
const W = {
  title: ["After the permit (K-SMART)", "പെർമിറ്റിന് ശേഷം (K-SMART)"],
  sub: ["Validity, next step, forms and property tax", "കാലാവധി, അടുത്ത ഘട്ടം, ഫോമുകൾ, കെട്ടിട നികുതി"],
  appNo: ["K-SMART application no.", "K-SMART അപേക്ഷാ നമ്പർ"], permitNo: ["Permit no.", "പെർമിറ്റ് നമ്പർ"],
  buildingNo: ["Building number", "കെട്ടിട നമ്പർ"], done: ["Done", "കഴിഞ്ഞു"], next: ["Next", "അടുത്തത്"],
  date: ["Date", "തീയതി"], submit: ["What to submit", "നൽകേണ്ടത്"], form: ["Form", "ഫോം"], time: ["Time", "സമയം"],
  expires: ["Permit valid until", "പെർമിറ്റ് കാലാവധി"], daysLeft: ["days left", "ദിവസം ബാക്കി"], expired: ["expired", "കാലാവധി കഴിഞ്ഞു"],
  extension: ["Extension before expiry (5 years)", "കാലാവധിക്ക് മുമ്പ് നീട്ടൽ (5 വർഷം)"], renewal: ["Renewal after expiry", "കാലാവധിക്ക് ശേഷം പുതുക്കൽ"],
  enterIssued: ["Enter the permit date to see its validity.", "കാലാവധി കാണാൻ പെർമിറ്റ് തീയതി നൽകുക."],
  tax: ["Property tax (Form 2 method)", "കെട്ടിട നികുതി (ഫോം 2 രീതി)"], rate: ["Basic rate (₹ per m², from the panchayat)", "അടിസ്ഥാന നിരക്ക് (₹/m², പഞ്ചായത്തിൽ നിന്ന്)"],
  zone: ["Zone", "മേഖല"], prime: ["Prime", "പ്രൈം"], secondary: ["Secondary (10 % less)", "സെക്കൻഡറി (10 % കുറവ്)"], tertiary: ["Tertiary (20 % less)", "ടെർഷ്യറി (20 % കുറവ്)"],
  costly: ["Granite / marble / timber floors", "ഗ്രാനൈറ്റ് / മാർബിൾ / തടി തറ"], ac: ["Central air conditioning", "സെൻട്രൽ എസി"],
  annual: ["Annual basic property tax, about", "വാർഷിക അടിസ്ഥാന കെട്ടിട നികുതി, ഏകദേശം"], noRate: ["Enter the basic rate to estimate the tax.", "നികുതി കണക്കാക്കാൻ അടിസ്ഥാന നിരക്ക് നൽകുക."],
  completionPlan: ["Completion plan (PDF): the drawings titled for the completion step", "പൂർത്തീകരണ പ്ലാൻ (PDF): പൂർത്തീകരണ ഘട്ടത്തിനുള്ള ഡ്രോയിംഗ്"],
  forms: ["Download the forms (PDF): notice to start, completion certificates, Form 2", "ഫോമുകൾ ഡൗൺലോഡ് (PDF): പണി തുടങ്ങൽ അറിയിപ്പ്, പൂർത്തീകരണ സർട്ടിഫിക്കറ്റുകൾ, ഫോം 2"],
  open: ["Open K-SMART", "K-SMART തുറക്കുക"],
} as const;

/** Easy mode: what to do on K-SMART once the permit is applied for, with the dates the user enters. */
export function PermitCard({ projectId, revision, model, busy, onSave, flash }: {
  projectId: string; revision: number; model: Model; busy: boolean; onSave: (m: Model) => Promise<unknown>; flash: (t: string, err?: boolean) => void;
}) {
  const [lang] = useLang();
  const w = (k: keyof typeof W) => W[k][lang === "ml" ? 1 : 0];
  const [s, setS] = useState<PermitStatus | null>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => { if (open) api.permit(projectId).then(setS).catch((e) => flash(e.message, true)); }, [open, projectId, revision]);  // eslint-disable-line react-hooks/exhaustive-deps
  const rec: Partial<PermitRecord> = model.project.permit ?? {};
  const set = (patch: Partial<PermitRecord>) => {
    const m = structuredClone(model);
    m.project.permit = { ...(m.project.permit ?? ({} as PermitRecord)), ...patch } as PermitRecord;
    void onSave(m);
  };
  const text = (k: "application_no" | "permit_no" | "building_no", label: string) => (
    <label className="field small grow">{label}
      <input className="input" key={`${k}-${rec[k] ?? ""}`} defaultValue={rec[k] ?? ""} disabled={busy} maxLength={60}
        onBlur={(e) => { if (e.target.value.trim() !== (rec[k] ?? "")) set({ [k]: e.target.value.trim() }); }} /></label>
  );
  return (
    <details className="card flat col cost-card" open={open} onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)} data-testid="permit-card">
      <summary><strong>{w("title")}</strong> <span className="tiny muted">{w("sub")}</span></summary>
      {open && !s && <div className="thinking"><i /><i /><i /></div>}
      {s && (
        <>
          <div className="row" style={{ flexWrap: "wrap", gap: 8 }}>{text("application_no", w("appNo"))}{text("permit_no", w("permitNo"))}</div>
          <ol className="permit-steps">
            {s.steps.map((st) => (
              <li key={st.key} className={st.done ? "done" : st.next ? "next" : ""}>
                <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
                  <strong className="grow">{st.done ? "✓ " : ""}{st.title}{st.next ? <span className="chip info tiny"> {w("next")}</span> : null}</strong>
                  {st.key === "building_no" ? text("building_no", w("buildingNo")) : (
                    <label className="field small">{w("date")}
                      <input className="input" type="date" value={st.value} disabled={busy} data-testid={`permit-${st.key}`}
                        onChange={(e) => set({ [st.key]: e.target.value || null } as Partial<PermitRecord>)} /></label>
                  )}
                </div>
                {(st.next || !st.done) && (
                  <div className="tiny muted">
                    <div><b>{w("submit")}:</b> {st.documents}</div>
                    <div><b>{w("form")}:</b> {st.form} · <b>{w("time")}:</b> {st.time} · {st.source}</div>
                  </div>
                )}
              </li>
            ))}
          </ol>
          {s.validity ? (
            <div className={`notice small ${s.validity.expired ? "warn" : ""}`} data-testid="permit-validity">
              <b>{w("expires")}: {new Date(s.validity.expires).toLocaleDateString(lang === "ml" ? "ml-IN" : "en-IN", { day: "numeric", month: "short", year: "numeric" })}</b>
              {" "}({s.validity.expired ? w("expired") : `${s.validity.days_left} ${w("daysLeft")}`}) · {w("extension")}: {money(s.validity.extension_fee)} · {w("renewal")}: {money(s.validity.renewal_fee)}
              <div className="tiny muted">{s.validity.note}</div>
            </div>
          ) : <p className="small muted">{w("enterIssued")}</p>}
          <div className="small"><strong>{w("tax")}</strong></div>
          <div className="row" style={{ flexWrap: "wrap", gap: 8 }}>
            <label className="field small">{w("rate")}
              <input className="input mono" type="number" min={0} step="any" inputMode="decimal" key={`r-${rec.tax_rate_m2 ?? ""}`} defaultValue={rec.tax_rate_m2 ?? ""} disabled={busy}
                onBlur={(e) => { const v = e.target.value.trim() === "" ? null : Number(e.target.value); if (v === null || (Number.isFinite(v) && v >= 0)) set({ tax_rate_m2: v }); }} /></label>
            <label className="field small">{w("zone")}
              <select className="input" value={rec.tax_zone ?? "prime"} disabled={busy} onChange={(e) => set({ tax_zone: e.target.value as PermitRecord["tax_zone"] })}>
                <option value="prime">{w("prime")}</option><option value="secondary">{w("secondary")}</option><option value="tertiary">{w("tertiary")}</option>
              </select></label>
            <label className="check small"><input type="checkbox" checked={!!rec.costly_floor} disabled={busy} onChange={(e) => set({ costly_floor: e.target.checked })} />{w("costly")}</label>
            <label className="check small"><input type="checkbox" checked={!!rec.central_ac} disabled={busy} onChange={(e) => set({ central_ac: e.target.checked })} />{w("ac")}</label>
          </div>
          {s.property_tax.annual != null ? (
            <div className="tb-out" data-testid="property-tax"><strong>{money(s.property_tax.annual)}</strong> <span className="small muted">{w("annual")} · {s.property_tax.plinth_m2} m² × ₹{s.property_tax.rate_m2} − {s.property_tax.deduction_pct} % + {s.property_tax.addition_pct} %</span></div>
          ) : <p className="small muted">{w("noRate")}</p>}
          <p className="tiny muted" style={{ margin: 0 }}>{s.property_tax.note}</p>
          <div className="row" style={{ flexWrap: "wrap", gap: 8 }}>
            <button className="btn" disabled={busy} onClick={async () => {
              try { await downloadArtifact(await api.exportFile(projectId, "forms")); } catch (x) { flash((x as Error).message, true); }
            }}>{w("forms")}</button>
            <button className="btn" disabled={busy} onClick={async () => {
              try { await downloadArtifact(await api.exportFile(projectId, "pdf", undefined, undefined, undefined, true)); } catch (x) { flash((x as Error).message, true); }
            }}>{w("completionPlan")}</button>
            <a className="btn ghost" href="https://ksmart.lsgkerala.gov.in" target="_blank" rel="noreferrer">{w("open")} ↗</a>
          </div>
        </>
      )}
    </details>
  );
}
