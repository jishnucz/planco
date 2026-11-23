import { useEffect, useState } from "react";
import { api, authedBlobUrl, fileToBase64, type SiteIssueT } from "../api";
import type { Derived } from "../types";

const STATUS: Record<SiteIssueT["status"], { label: string; chip: string }> = {
  open: { label: "Open", chip: "err" },
  in_progress: { label: "Being fixed", chip: "warn" },
  awaiting_inspection: { label: "Ready for inspection", chip: "info" },
  resolved: { label: "Fixed", chip: "ok" },
};
// the next step for each status, in site language
const NEXT: Record<SiteIssueT["status"], { to: SiteIssueT["status"]; label: string }[]> = {
  open: [{ to: "in_progress", label: "Work started" }],
  in_progress: [{ to: "awaiting_inspection", label: "Ready for inspection" }],
  awaiting_inspection: [{ to: "resolved", label: "Checked: fixed" }, { to: "in_progress", label: "Not right: send back" }],
  resolved: [{ to: "open", label: "Reopen" }],
};

/** Problems found on site: what, where, who fixes it, photos, and where each one stands. */
export function SiteProblems({ projectId, derived, onClose }: { projectId: string; derived: Derived; onClose: () => void }) {
  const [list, setList] = useState<SiteIssueT[] | null>(null);
  const [filter, setFilter] = useState<"todo" | "inspect" | "fixed" | "all">("todo");
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ text: string; err?: boolean } | null>(null);
  const load = () => api.issues(projectId).then(setList).catch((e) => setMsg({ text: (e as Error).message, err: true }));
  useEffect(() => { void load(); }, [projectId]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {  // Escape goes back to the plan, but never while a problem is being typed (it would be lost)
    if (adding) return;
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [adding, onClose]);
  const places = [...derived.floors.flatMap((f) => f.rooms.filter((r) => r.valid).map((r) => `${f.name}: ${r.name}`)), "Outside / site", "Roof / terrace"];
  const people = [...new Set((list ?? []).map((i) => i.assigned_to).filter(Boolean))];
  const shown = (list ?? []).filter((i) => filter === "all" || (filter === "todo" ? i.status === "open" || i.status === "in_progress"
    : filter === "inspect" ? i.status === "awaiting_inspection" : i.status === "resolved"));
  const count = (st: SiteIssueT["status"][]) => (list ?? []).filter((i) => st.includes(i.status)).length;
  const run = async (f: () => Promise<unknown>, done: string) => {
    setBusy(true);
    setMsg(null);
    try { await f(); await load(); setMsg({ text: done }); } catch (e) { setMsg({ text: (e as Error).message, err: true }); } finally { setBusy(false); }
  };
  return (
    <div className="site-problems col" role="dialog" aria-label="Site problems">
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <button className="btn" onClick={onClose}>← Back to the plan</button>
        <h2 className="grow" style={{ margin: 0 }}>Site problems</h2>
        <button className="btn" disabled={busy} onClick={async () => {
          const url = await authedBlobUrl(`/api/projects/${projectId}/issues-report`);
          const a = document.createElement("a");
          a.href = url; a.download = "site_inspection_report.pdf"; a.click();
          setTimeout(() => URL.revokeObjectURL(url), 5000);
        }}>Print inspection report (PDF)</button>
      </div>
      <p className="small muted" style={{ margin: 0 }}>Write down each problem found on site, where it is and who should fix it. Move it along as the work is done.</p>
      {msg && <div className={"notice small" + (msg.err ? " err" : "")} role="status">{msg.text}</div>}
      {!adding ? <button className="btn primary easy-big" onClick={() => setAdding(true)}>+ Record a problem</button>
        : <NewProblem places={places} people={people} busy={busy} onCancel={() => setAdding(false)}
          onSave={(body) => run(async () => { await api.createIssue(projectId, body); setAdding(false); }, "Problem recorded.")} />}
      <div className="seg" role="group" aria-label="Show">
        <button aria-pressed={filter === "todo"} onClick={() => setFilter("todo")}>To fix ({count(["open", "in_progress"])})</button>
        <button aria-pressed={filter === "inspect"} onClick={() => setFilter("inspect")}>To inspect ({count(["awaiting_inspection"])})</button>
        <button aria-pressed={filter === "fixed"} onClick={() => setFilter("fixed")}>Fixed ({count(["resolved"])})</button>
        <button aria-pressed={filter === "all"} onClick={() => setFilter("all")}>All</button>
      </div>
      {list === null ? <p className="small muted">Loading…</p> : shown.length === 0 ? <p className="small muted">Nothing here.</p> : shown.map((i) => (
        <div key={i.id} className="card col problem">
          <div className="row" style={{ gap: 8 }}>
            <strong className="grow">#{i.number} {i.title}</strong>
            <span className={`chip ${STATUS[i.status].chip}`}>{STATUS[i.status].label}</span>
          </div>
          <span className="small"><strong>Where:</strong> {i.location || "not given"} · <strong>Who fixes it:</strong> {i.assigned_to || "not assigned"}</span>
          {i.details && <span className="small">{i.details}</span>}
          {i.photos.length > 0 && <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>{i.photos.map((ph) => <Photo key={ph.n} path={`/api/projects/${projectId}/issues/${i.id}/photos/${ph.n}`} alt={ph.filename} />)}</div>}
          <span className="tiny muted">Last update: {new Date(i.history[i.history.length - 1]?.at ?? i.updated_at).toLocaleString()} by {i.history[i.history.length - 1]?.by}
            {i.history[i.history.length - 1]?.note ? ` — ${i.history[i.history.length - 1].note}` : ""}</span>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            {NEXT[i.status].map((n) => (
              <button key={n.to} className={"btn" + (n.to === "resolved" ? " primary" : "")} disabled={busy} onClick={() => {
                const note = window.prompt(`${n.label}: add a note (optional)`) ?? "";
                void run(() => api.updateIssue(projectId, i.id, { status: n.to, note }), `#${i.number}: ${STATUS[n.to].label}.`);
              }}>{n.label}</button>
            ))}
            <label className="btn ghost">Add photo<input type="file" accept="image/*" capture="environment" hidden disabled={busy} onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) void run(async () => api.updateIssue(projectId, i.id, { add_photos: [{ filename: f.name, content_base64: await fileToBase64(f) }] }), "Photo added.");
            }} /></label>
          </div>
        </div>
      ))}
    </div>
  );
}

function NewProblem({ places, people, busy, onSave, onCancel }: {
  places: string[]; people: string[]; busy: boolean; onCancel: () => void;
  onSave: (b: { title: string; location: string; details: string; assigned_to: string; photos: { filename: string; content_base64: string }[] }) => void;
}) {
  const [title, setTitle] = useState("");
  const [location, setLocation] = useState("");
  const [details, setDetails] = useState("");
  const [who, setWho] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  return (
    <form className="card col" onSubmit={async (e) => {
      e.preventDefault();
      onSave({ title, location, details, assigned_to: who, photos: await Promise.all(files.slice(0, 5).map(async (f) => ({ filename: f.name, content_base64: await fileToBase64(f) }))) });
    }}>
      <label className="field">What is the problem?<input className="input easy-input" required value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Crack in the lintel over the kitchen window" /></label>
      <label className="field">Where is it?<select className="input easy-input" value={location} onChange={(e) => setLocation(e.target.value)}>
        <option value="">Choose a room or place</option>{places.map((p) => <option key={p}>{p}</option>)}</select></label>
      <label className="field">More details (optional)<textarea className="input" rows={3} value={details} onChange={(e) => setDetails(e.target.value)} /></label>
      <label className="field">Who should fix it?<input className="input easy-input" list="kbp-people" value={who} onChange={(e) => setWho(e.target.value)} placeholder="e.g. Mason Babu, electrician" /></label>
      <datalist id="kbp-people">{people.map((p) => <option key={p} value={p} />)}</datalist>
      <label className="field">Photo (optional)<input type="file" accept="image/*" capture="environment" multiple onChange={(e) => setFiles([...(e.target.files ?? [])])} /></label>
      <div className="row" style={{ gap: 8 }}>
        <button className="btn primary easy-big" disabled={busy || !title.trim()} type="submit">Save the problem</button>
        <button className="btn" type="button" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

function Photo({ path, alt }: { path: string; alt: string }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    let u = "";
    authedBlobUrl(path).then((x) => { u = x; setUrl(x); }).catch(() => undefined);
    return () => { if (u) URL.revokeObjectURL(u); };
  }, [path]);
  return url ? <a href={url} target="_blank" rel="noreferrer"><img src={url} alt={alt} className="problem-photo" /></a> : <span className="problem-photo" />;
}
