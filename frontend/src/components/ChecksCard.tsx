import { useState } from "react";
import { fmt, useLang } from "../i18n";
import type { Analysis } from "../types";

/** Problems the checks found, each with a suggested fix the user applies or dismisses: nothing is changed by itself.
 *  Below them, the room-by-room window and ventilation table. */
export function ChecksCard({ analysis, busy, onOps }: {
  analysis: Analysis; busy: boolean; onOps: (ops: Record<string, unknown>[]) => Promise<unknown>;
}) {
  const [lang, , t] = useLang();
  const [showTable, setShowTable] = useState(false);
  const list = analysis.suggestions ?? [];
  const open = list.filter((s) => !s.dismissed);
  const dismissed = list.filter((s) => s.dismissed);
  const vent = analysis.ventilation ?? [];
  // errors without a ready-made fix (e.g. a room no door reaches): shown so the card never says "no problems" over them
  const errors = analysis.issues.filter((i) => i.severity === "error");
  const count = open.length + errors.length;
  return (
    <div className="card flat col checks-card" data-testid="checks">
      <strong>{count ? fmt(t("chkTitle"), { n: count }) : t("chkNone")}</strong>
      <p className="tiny muted" style={{ margin: 0 }}>{t("chkNote")}</p>
      {errors.map((i, k) => (
        <div key={`${i.code}-${k}`} className="check-item col" data-testid="check-error">
          <span className="small">{lang === "ml" ? issueMl(i, analysis) : i.message}</span>
        </div>
      ))}
      {open.map((s) => (
        <div key={s.key} className="check-item col">
          <span className="small"><strong>{lang === "ml" && s.title_ml ? s.title_ml : s.title}</strong></span>
          <span className="small muted">{lang === "ml" && s.message_ml ? s.message_ml : s.message}</span>
          {s.proposal && <span className="small">{fmt(t("chkSuggested"), { x: lang === "ml" && s.proposal.label_ml ? s.proposal.label_ml : s.proposal.label })}</span>}
          {s.no_fix && <span className="small">{lang === "ml" && s.no_fix_ml ? s.no_fix_ml : s.no_fix}</span>}
          <div className="row" style={{ gap: 8 }}>
            {s.proposal && <button className="btn sm primary" disabled={busy} onClick={() => void onOps(s.proposal!.ops)}>{t("chkApply")}</button>}
            <button className="btn sm" disabled={busy} onClick={() => void onOps([{ op: "dismiss_finding", key: s.key }])}>{t("chkDismiss")}</button>
          </div>
        </div>
      ))}
      {dismissed.length > 0 && (
        <details className="small"><summary>{t("chkDismissed")} ({dismissed.length})</summary>
          {dismissed.map((s) => (
            <div key={s.key} className="row" style={{ gap: 8, marginTop: 4 }}>
              <span className="grow">{lang === "ml" && s.title_ml ? s.title_ml : s.title}</span>
              <button className="btn sm ghost" disabled={busy} onClick={() => void onOps([{ op: "dismiss_finding", key: s.key, restore: true }])}>{t("chkShowAgain")}</button>
            </div>
          ))}
        </details>
      )}
      {vent.length > 0 && (
        <button className="btn sm ghost" style={{ alignSelf: "flex-start" }} aria-expanded={showTable} onClick={() => setShowTable(!showTable)}>
          {t(showTable ? "ventHide" : "ventShow")}</button>
      )}
      {showTable && (
        <table className="tiny vent-table">
          <thead><tr><th>{t("vRoom")}</th><th>{t("vWindows")}</th><th>{t("vVents")}</th><th>{t("vOutside")}</th><th>{t("vRatio")}</th><th></th></tr></thead>
          <tbody>
            {vent.map((r) => (
              <tr key={r.room_id} title={r.note}>
                <td>{r.room}<br /><span className="muted">{r.floor}</span></td>
                <td>{r.windows}</td><td>{r.ventilators}</td><td>{r.outside_openings}</td>
                <td>{r.opening_area_m2} / {r.floor_area_m2} m² ({Math.round(r.ratio * 100)}%)</td>
                <td><span className={`chip ${r.status === "ok" ? "ok" : r.status === "check" ? "warn" : "err"}`}>{t(r.status === "ok" ? "vOk" : r.status === "check" ? "vCheck" : "vProblem")}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {vent.length > 0 && <p className="tiny muted" style={{ margin: 0 }}>{t("ventNote")}</p>}
    </div>
  );
}

const ISSUE_ML: Record<string, string> = {
  room_unreachable: "{room}-ലേക്ക് പ്രവേശന വഴിയിൽ നിന്ന് വാതിലിലൂടെ എത്താനാവില്ല.",
  plot_missing: "പ്ലോട്ടിന്റെ അതിർത്തി നൽകിയിട്ടില്ല.",
  room_overlap: "{room} മറ്റൊരു മുറിയുടെ മുകളിൽ കയറി നിൽക്കുന്നു.",
  rooms_disconnected: "ചില മുറികൾ വീടിനോട് ചേർന്നിട്ടില്ല.",
  room_gap: "മുറികൾക്കിടയിൽ വിടവുണ്ട്.",
  building_outside_plot: "കെട്ടിടം പ്ലോട്ടിന് പുറത്തേക്ക് നീളുന്നു.",
  beyond_setback_line: "{room} ഒഴിച്ചിടേണ്ട സ്ഥലത്തേക്ക് (സെറ്റ്ബാക്ക്) കയറുന്നു.",
  openings_overlap: "ഒരേ ഭിത്തിയിലെ രണ്ട് വാതിലുകൾ / ജനലുകൾ കൂടിക്കലരുന്നു.",
  opening_at_junction: "ഒരു വാതിലോ ജനലോ ഭിത്തികൾ ചേരുന്നിടത്താണ്; അൽപ്പം നീക്കുക.",
};

/** The error in Malayalam when it is one of the common ones; the English text otherwise. */
function issueMl(i: Analysis["issues"][number], analysis: Analysis): string {
  const text = ISSUE_ML[i.code];
  if (!text) return i.message;
  const rooms = analysis.derived.floors.flatMap((f) => f.rooms);
  const room = i.entity_ids.map((id) => rooms.find((r) => r.id === id)?.name).find(Boolean) ?? "";
  return fmt(text, { room });
}
