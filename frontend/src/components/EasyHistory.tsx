import { useEffect, useState } from "react";
import { api } from "../api";
import { fmt, useLang, type Key } from "../i18n";
import type { CompareResult } from "../types";
import { PlanThumbnail } from "./PlanDrawing";

type Version = Awaited<ReturnType<typeof api.versions>>[number];

const WORD: Record<string, Key> = { added: "hAdded", removed: "hRemoved", modified: "hChanged" };
export const versionName = (v: Version, t: (k: Key) => string) => v.kind === "original" ? t("hOriginal") : v.label || fmt(t("hVersion"), { n: v.number });

/** Easy mode: what changed since the original (or any saved version), with a way back. Nothing changes until the user restores. */
export function EasyHistory({ projectId, revision, busy, onRestore }: {
  projectId: string; revision: number; busy: boolean; onRestore: (versionId: string) => Promise<unknown>;
}) {
  const [lang, , t] = useLang();
  const name = (v: Version) => versionName(v, t);
  const lower = (x: string) => (lang === "en" ? x.toLowerCase() : x);
  const [versions, setVersions] = useState<Version[]>([]);
  const [base, setBase] = useState<Version | null>(null);
  const [cmp, setCmp] = useState<CompareResult | null>(null);
  const [label, setLabel] = useState("");
  const [err, setErr] = useState("");
  const load = () => api.versions(projectId).then((vs) => {
    setVersions(vs);
    // compare with the original drawing when there is one, else the oldest saved version
    setBase((b) => vs.find((v) => v.id === b?.id) ?? vs.find((v) => v.kind === "original") ?? vs[vs.length - 1] ?? null);
  }).catch((e) => setErr(e.message));
  useEffect(() => { void load(); }, [projectId, revision]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    setCmp(null);
    if (base) api.compare(projectId, base.id).then(setCmp).catch((e) => setErr(e.message));
  }, [projectId, base?.id, revision]);  // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="card flat col easy-history" data-testid="easy-history">
      <strong>{t("hTitle")}</strong>
      {err && <div className="notice err small">{err}</div>}
      {!versions.length && <p className="small muted" style={{ margin: 0 }}>{t("hNone")}</p>}
      {base && (
        <>
          <label className="field small">{t("hCompare")}
            <select className="input" value={base.id} onChange={(e) => setBase(versions.find((v) => v.id === e.target.value) ?? null)}>
              {versions.map((v) => <option key={v.id} value={v.id}>{name(v)} · {new Date(v.created_at).toLocaleDateString()}</option>)}
            </select></label>
          {!cmp ? <span className="small muted">{t("hComparing")}</span> : (
            <>
              <div className="row easy-history-pics">
                {([[name(base), cmp.before], [t("hNow"), cmp.after]] as const).map(([name, d]) => (
                  <figure key={name} className="col grow" style={{ gap: 2, margin: 0 }}>
                    {d.floors[0] && <PlanThumbnail floor={d.floors[0]} plot={d.plot.boundary} width={170} height={120} />}
                    <figcaption className="tiny muted">{name}</figcaption>
                  </figure>
                ))}
              </div>
              {base.same_as_current || !cmp.changes.length
                ? <p className="small" style={{ margin: 0 }}>{fmt(t("hSame"), { x: lower(name(base)) })}</p>
                : (
                  <ul className="easy-changes small">
                    {cmp.changes.map((c, i) => (
                      <li key={i}><strong>{WORD[c.change] ? t(WORD[c.change]) : c.change}: {c.name}</strong>{c.floor ? ` (${c.floor})` : ""}
                        {c.before && c.before === c.after ? null  // same size: say what else changed (moved, renamed)
                          : (c.before || c.after) && <span className="muted"> {c.before ? `${c.before} → ` : ""}{c.after ?? ""}</span>}
                        {c.detail && c.detail !== "resized" && <span className="muted"> · {c.detail}</span>}
                        {c.area_delta_m2 ? <span className="muted"> ({c.area_delta_m2 > 0 ? "+" : ""}{c.area_delta_m2} m²)</span> : null}</li>
                    ))}
                  </ul>
                )}
              {!base.same_as_current && (
                <div><button className="btn" disabled={busy} onClick={() => {
                  if (window.confirm(fmt(t("hGoBackConfirm"), { x: name(base) }))) void onRestore(base.id);
                }}>{fmt(t("hGoBack"), { x: lower(name(base)) })}</button></div>
              )}
            </>
          )}
        </>
      )}
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <input className="input grow" placeholder={t("hNamePh")} value={label} maxLength={80} onChange={(e) => setLabel(e.target.value)} />
        <button className="btn" disabled={busy} onClick={async () => {
          try { await api.saveVersion(projectId, label.trim() || t("hSavedCopy")); setLabel(""); await load(); } catch (e) { setErr((e as Error).message); }
        }}>{t("hKeep")}</button>
      </div>
    </div>
  );
}
