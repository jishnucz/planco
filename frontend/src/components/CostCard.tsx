import { useEffect, useState } from "react";
import { api, downloadArtifact } from "../api";
import { fmt, useLang } from "../i18n";
import type { Model, Quantities } from "../types";

const money = (n: number) => `₹${n.toLocaleString("en-IN", { maximumFractionDigits: 0 })}`;

/** Easy mode: material quantities from the plan, priced only with the rates the user types in. */
export function CostCard({ projectId, revision, model, busy, onSave, flash }: {
  projectId: string; revision: number; model: Model; busy: boolean; onSave: (m: Model) => Promise<unknown>; flash: (t: string, err?: boolean) => void;
}) {
  const [, , t] = useLang();
  const [q, setQ] = useState<Quantities | null>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => { if (open) api.quantities(projectId).then(setQ).catch((e) => flash(e.message, true)); }, [open, projectId, revision]);  // eslint-disable-line react-hooks/exhaustive-deps
  const rates = model.building.estimate.rates ?? {};
  const setRate = (id: string, text: string) => {
    const v = text.trim() === "" ? null : Number(text);
    if (v !== null && (!Number.isFinite(v) || v < 0)) { flash(t("costBadRate"), true); return; }
    if ((rates[id] ?? null) === v) return;
    const m = structuredClone(model);
    const next = { ...rates };
    if (v === null) delete next[id]; else next[id] = v;
    m.building.estimate.rates = next;
    void onSave(m);
  };
  return (
    <details className="card flat col cost-card" open={open} onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)} data-testid="cost-card">
      <summary><strong>{t("costTitle")}</strong> <span className="tiny muted">{t("costSub")}</span></summary>
      {open && !q && <div className="thinking"><i /><i /><i /> {t("costCalc")}</div>}
      {q && (
        <>
          <div className="notice small">{q.disclaimer} {t("costRateNote")}</div>
          <table className="data cost-table">
            <thead><tr><th>{t("costItem")}</th><th>{t("costQty")}</th><th>{t("costRate")}</th><th>{t("costAmount")}</th></tr></thead>
            <tbody>
              {q.items.map((i) => (
                <tr key={i.id}>
                  <td><span className="small">{i.description}</span>
                    <details className="tiny muted"><summary>{t("costHow")}</summary>{i.method}{i.allowance ? ` Allowance: ${i.allowance}.` : ""}{i.excludes ? ` Not included: ${i.excludes}.` : ""}</details></td>
                  <td className="mono">{i.quantity} {i.unit}</td>
                  <td><input className="input mono cost-rate" type="number" min={0} step="any" inputMode="decimal" aria-label={`Rate for ${i.description}, rupees per ${i.unit}`}
                    key={`${i.id}-${rates[i.id] ?? ""}`} defaultValue={rates[i.id] ?? ""} placeholder={`per ${i.unit}`} disabled={busy}
                    onBlur={(e) => setRate(i.id, e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} /></td>
                  <td className="mono">{i.amount == null ? <span className="muted">-</span> : money(i.amount)}</td>
                </tr>
              ))}
            </tbody>
            {q.cost && q.cost.priced_items > 0 && (
              <tfoot><tr><th colSpan={3}>{fmt(t("costTotal"), { n: q.cost.priced_items, all: q.cost.items })}</th>
                <th className="mono" data-testid="cost-total">{money(q.cost.total)}</th></tr></tfoot>
            )}
          </table>
          {q.cost && <p className="tiny muted" style={{ margin: 0 }}>{q.cost.note}</p>}
          <div><button className="btn" disabled={busy} onClick={async () => {
            try { await downloadArtifact(await api.exportFile(projectId, "csv")); } catch (e) { flash((e as Error).message, true); }
          }}>{t("costCsv")}</button></div>
        </>
      )}
    </details>
  );
}
