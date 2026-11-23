import { useEffect, useState } from "react";
import { api } from "../api";
import type { Analysis, Floor, ProjectPayload } from "../types";
import type { Selection } from "./CadCanvas";
import { PlanThumbnail } from "./PlanDrawing";

const SEV: Record<string, string> = { error: "err", warning: "warn", info: "info" };

export function ValidationPanel({ analysis, floors, onSelect, onFloor }: {
  analysis: Analysis; floors: Floor[]; onSelect: (s: Selection) => void; onFloor: (i: number) => void;
}) {
  const issues = analysis.issues;
  const counts = { error: 0, warning: 0, info: 0 } as Record<string, number>;
  issues.forEach((i) => { counts[i.severity] += 1; });
  const c = analysis.completeness;
  return (
    <div className="col" style={{ gap: 12 }}>
      <div className="row">
        <span className={"chip " + (counts.error ? "err" : "ok")}><span className="dot" />{counts.error} errors</span>
        <span className="chip warn">{counts.warning} warnings</span>
        <span className="chip">{counts.info} notes</span>
      </div>
      {issues.length === 0 && <p className="small muted">No geometry issues found.</p>}
      {(["error", "warning", "info"] as const).map((sev) => issues.filter((i) => i.severity === sev).map((i, k) => (
        <button key={sev + k} className="list-item" style={{ border: 0, background: "transparent", textAlign: "left", alignItems: "flex-start" }}
          onClick={() => {
            const fi = floors.findIndex((f) => f.id === i.floor_id);
            if (fi >= 0) onFloor(fi);
            const f = floors[Math.max(fi, 0)];
            const id = i.entity_ids.find((e) => f?.rooms.some((r) => r.id === e) || f?.openings.some((o) => o.id === e));
            if (id) onSelect({ kind: f.rooms.some((r) => r.id === id) ? "room" : "opening", id });
          }}>
          <span className={"chip " + SEV[sev]} style={{ marginTop: 1 }}>{sev}</span>
          <span className="small">{i.message}</span>
        </button>
      )))}
      <div className="card flat col">
        <div className="section-title">Missing or conflicting information</div>
        {c.conflicts.map((x, i) => <div key={"c" + i} className="notice err small">{x.message}</div>)}
        {c.missing.map((x, i) => <div key={"m" + i} className="small">{x.blocking ? <strong>Required: </strong> : "• "}{x.question}</div>)}
        {!c.conflicts.length && !c.missing.length && <span className="small muted">Nothing missing.</span>}
      </div>
    </div>
  );
}

const STATUS: Record<string, [string, string]> = {
  pass: ["ok", "Pass"], fail: ["err", "Fail"], needs_info: ["warn", "Needs information"],
  requires_review: ["info", "Requires professional review"], not_implemented: ["", "Not checked"],
};

export function RulesPanel({ analysis }: { analysis: Analysis }) {
  const rs = analysis.rules;
  const implemented = rs.results.filter((r) => r.status !== "not_implemented");
  const missing = rs.results.filter((r) => r.status === "not_implemented");
  return (
    <div className="col" style={{ gap: 12 }}>
      <div className="notice">{rs.compliance_claim}</div>
      <p className="tiny muted"><strong>{rs.title ?? "Rule set"}</strong> · version {rs.version}. {rs.notes}</p>
      {implemented.map((r, i) => (
        <div key={i} className="card flat col" style={{ gap: 5 }}>
          <div className="row"><strong className="grow small">{r.title}</strong><span className={"chip " + STATUS[r.status][0]}>{STATUS[r.status][1]}</span></div>
          <div className="small">{r.message}</div>
          {r.indicative && <div className="tiny muted">Indicative result against the draft value: {r.indicative}</div>}
          {r.source && <div className="tiny muted">Source: {r.source.document} — {r.source.clause}</div>}
          <div className="tiny muted">Verification: {r.verification?.status ?? "unverified"}{r.verification?.verified_on ? ` on ${r.verification.verified_on}` : ""} · Effective: {r.effective_date}</div>
        </div>
      ))}
      <div className="card flat col">
        <div className="section-title">Not checked by this tool ({missing.length})</div>
        {missing.map((r, i) => <div key={i} className="small">• {r.title}</div>)}
      </div>
    </div>
  );
}

const AUTO: Record<string, [string, string]> = { ok: ["ok", "OK"], attention: ["warn", "Attention"], blocked: ["err", "Blocked"], info: ["info", "Info"] };

export function ReviewPanel({ data, busy, onUpdate }: {
  data: ProjectPayload; busy: boolean; onUpdate: (item: string, status: string, note: string) => void;
}) {
  const rv = data.analysis.review;
  return (
    <div className="col" style={{ gap: 12 }}>
      <div className="row"><h3 className="grow">Professional review</h3><span className="chip">{rv.resolved}/{rv.total} resolved</span></div>
      <div className="notice info small">{rv.statement}</div>
      {data.analysis.jurisdiction && (
        <div className="card flat col" style={{ gap: 6 }}>
          <div className="section-title" style={{ margin: 0 }}>Submission ({data.analysis.jurisdiction.name})</div>
          <div className="small"><strong>Drawing title:</strong> {data.analysis.jurisdiction.title}</div>
          {data.analysis.jurisdiction.submission.portal ? (
            <div className="small">Portal: <strong>{data.analysis.jurisdiction.submission.portal}</strong>
              {data.analysis.jurisdiction.submission.url && <> · <a href={data.analysis.jurisdiction.submission.url} target="_blank" rel="noreferrer">{data.analysis.jurisdiction.submission.url}</a></>}
              {!data.analysis.jurisdiction.submission.verified && <span className="chip warn" style={{ marginLeft: 6 }}>unverified</span>}</div>
          ) : <div className="small muted">No submission workflow configured for this state.</div>}
          <div className="tiny muted">{data.analysis.jurisdiction.submission.note}</div>
          {data.analysis.jurisdiction.submission.commonly_requested.length > 0 && (
            <>
              <div className="small"><strong>Usually asked for</strong> <span className="tiny muted">({data.analysis.jurisdiction.submission.commonly_requested_note})</span></div>
              {data.analysis.jurisdiction.submission.commonly_requested.map((x, i) => <div key={i} className="small">• {x}</div>)}
            </>
          )}
        </div>
      )}
      {rv.items.map((it) => (
        <div key={it.id} className="card flat col" style={{ gap: 6 }}>
          <div className="row"><span className="section-title grow" style={{ margin: 0 }}>{it.category}</span>
            <span className={"chip " + AUTO[it.auto_status][0]}>{AUTO[it.auto_status][1]}</span></div>
          <strong className="small">{it.title}</strong>
          <div className="small muted">{it.detail}</div>
          <div className="row">
            <select className="input" style={{ width: 160 }} value={it.manual.status} disabled={busy}
              onChange={(e) => onUpdate(it.id, e.target.value, it.manual.note)} aria-label={`Review status for ${it.category}`}>
              <option value="open">Open</option><option value="resolved">Resolved</option><option value="not_applicable">Not applicable</option>
            </select>
            {it.manual.reviewer && <span className="tiny muted">by {it.manual.reviewer}</span>}
          </div>
          <input className="input small" placeholder="Reviewer note" defaultValue={it.manual.note} key={it.id + it.manual.note} disabled={busy}
            onBlur={(e) => e.target.value !== it.manual.note && onUpdate(it.id, it.manual.status, e.target.value)} />
        </div>
      ))}
    </div>
  );
}

export function HistoryPanel({ data, busy, onRestore }: { data: ProjectPayload; busy: boolean; onRestore: (vid: string) => void }) {
  const [versions, setVersions] = useState<Awaited<ReturnType<typeof api.versions>>>([]);
  const [label, setLabel] = useState("");
  const [cmp, setCmp] = useState<Awaited<ReturnType<typeof api.compare>> | null>(null);
  const [cmpLabel, setCmpLabel] = useState("");
  const [audit, setAudit] = useState<Awaited<ReturnType<typeof api.audit>>>([]);
  const load = () => {
    api.versions(data.id).then(setVersions).catch(() => undefined);
    api.audit(data.id).then(setAudit).catch(() => undefined);
  };
  useEffect(load, [data.id, data.revision]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="col" style={{ gap: 12 }}>
      <div className="row">
        <input className="input" placeholder="Version label, e.g. Client review 1" value={label} onChange={(e) => setLabel(e.target.value)} />
        <button className="btn primary" disabled={busy} onClick={async () => { await api.saveVersion(data.id, label); setLabel(""); load(); }}>Save version</button>
      </div>
      <table className="data">
        <thead><tr><th>#</th><th>Label</th><th>Saved</th><th /></tr></thead>
        <tbody>
          {versions.map((v) => (
            <tr key={v.id}>
              <td className="mono">{v.number}</td><td>{v.label}<div className="tiny muted">{v.kind}</div></td>
              <td className="tiny">{new Date(v.created_at).toLocaleString()}</td>
              <td><div className="row" style={{ gap: 4 }}>
                <button className="btn sm" onClick={async () => { setCmp(await api.compare(data.id, v.id)); setCmpLabel(`v${v.number} → current`); }}>Compare</button>
                <button className="btn sm" disabled={busy} onClick={() => { if (window.confirm(`Restore version ${v.number}? The current state is saved as a version first.`)) onRestore(v.id); }}>Restore</button>
              </div></td>
            </tr>
          ))}
        </tbody>
      </table>
      {cmp && (
        <div className="card flat col">
          <div className="row"><strong className="grow">Changes {cmpLabel}</strong><button className="btn sm ghost" onClick={() => setCmp(null)}>Close</button></div>
          <div className="small">{cmp.summary}</div>
          <div className="row" style={{ alignItems: "flex-start" }}>
            {([["Before", cmp.before], ["After (current)", cmp.after]] as const).map(([label, d]) => (
              <div key={label} className="col grow" style={{ gap: 2 }}>
                <span className="tiny muted">{label}</span>
                {d.floors[0] && <PlanThumbnail floor={d.floors[0]} plot={d.plot.boundary} width={160} height={120} />}
              </div>
            ))}
          </div>
          {cmp.changes.length > 0 && (
            <table className="data"><tbody>
              {cmp.changes.map((c, i) => <tr key={i}><td>{c.name}<div className="tiny muted">{c.kind}{c.floor ? ` · ${c.floor}` : ""}</div></td>
                <td><span className={"chip " + (c.change === "added" ? "ok" : c.change === "removed" ? "err" : "warn")}>{c.change}</span></td>
                <td className="tiny">{c.before ? `${c.before} → ` : ""}{c.after ?? ""}{c.area_delta_m2 ? ` (${c.area_delta_m2 > 0 ? "+" : ""}${c.area_delta_m2} m²)` : ""}{c.detail ? ` · ${c.detail}` : ""}</td></tr>)}
            </tbody></table>
          )}
          {cmp.quantities.length > 0 && (
            <>
              <div className="section-title" style={{ marginTop: 6 }}>Quantity differences</div>
              <table className="data"><tbody>
                {cmp.quantities.map((q, i) => <tr key={i}><td className="small">{q.item}</td>
                  <td className="mono tiny">{q.before} → {q.after} {q.unit}</td><td className="mono tiny">{q.delta > 0 ? "+" : ""}{q.delta}</td></tr>)}
              </tbody></table>
            </>
          )}
        </div>
      )}
      <div className="card flat col">
        <div className="section-title">Audit log</div>
        {audit.slice(0, 40).map((a, i) => (
          <div key={i} className="row tiny"><span className="mono muted">{new Date(a.created_at).toLocaleTimeString()}</span><span>{a.action}</span>
            {typeof a.detail?.revision === "number" && <span className="muted">r{String(a.detail.revision)}</span>}</div>
        ))}
      </div>
    </div>
  );
}
