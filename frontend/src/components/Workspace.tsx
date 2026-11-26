import { useCallback, useEffect, useMemo, useState } from "react";
import { AccountMenu } from "./AccountMenu";
import { api, ApiError, downloadArtifact, CAD_VERSIONS, getCadVersion, setCadVersion, type CadVersion } from "../api";
import type { Alternative, ArtifactT, Model, ProjectPayload, XY } from "../types";
import { formatArea } from "../units";
import { AssistantPanel } from "./Assistant";
import { CadCanvas, type Selection, type Tool } from "./CadCanvas";
import { Inspector } from "./Inspector";
import { HistoryPanel, ReviewPanel, RulesPanel, ValidationPanel } from "./Panels";
import { DEFAULT_LAYERS, PlanThumbnail, type Layers, type Underlay } from "./PlanDrawing";
import { ChecksCard } from "./ChecksCard";
import { ProjectName } from "./ProjectName";
import { SiteProblems } from "./SiteProblems";
import { SetupDialog } from "./SetupDialog";
import { DEFAULT_LOOK, House3D, type Look } from "./House3D";
import { PresentationBoard } from "./PresentationBoard";
import { QuantitiesPanel, SitePanel } from "./SitePanels";

type Tab = "assistant" | "properties" | "site" | "quantities" | "visualize" | "validation" | "rules" | "review" | "history";
type SaveState = { kind: "saved" } | { kind: "saving" } | { kind: "error"; message: string };
const ACTION_LABEL: Record<string, string> = {
  "ops.editor": "drawing edit", "ops.assistant": "assistant edit", "model.update": "project edit", "generate.select": "layout choice",
  "history.undo": "undo", "history.redo": "redo", "version.restore": "version restore", "review.update": "review update",
  "reference.import": "DXF import", "reference.update": "reference change", "project.create": "creation",
};

function setbackRect(model: Model): XY[] | null {
  const b = model.plot.boundary;
  const s = model.plot.setbacks;
  if (b.length !== 4 || !model.plot.road_side || [s.front, s.rear, s.left, s.right].some((v) => v == null)) return null;
  const xs = b.map((p) => p.x), ys = b.map((p) => p.y);
  const [minx, maxx, miny, maxy] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  // (sheet S, N, W, E) for each road side
  const map = { S: ["front", "rear", "left", "right"], N: ["rear", "front", "right", "left"], W: ["right", "left", "front", "rear"], E: ["left", "right", "rear", "front"] } as const;
  const [ss, nn, ww, ee] = map[model.plot.road_side].map((k) => s[k] as number);
  return [[minx + ww, miny + ss], [maxx - ee, miny + ss], [maxx - ee, maxy - nn], [minx + ww, maxy - nn]];
}

export function Workspace({ projectId, onExit, onOpenProject, onEasy }: { projectId: string; onExit: () => void; onOpenProject?: (id: string) => void; onEasy?: () => void }) {
  const [data, setData] = useState<ProjectPayload | null>(null);
  const [error, setError] = useState("");
  const [floorIdx, setFloorIdx] = useState(0);
  const [tool, setTool] = useState<Tool>("select");
  const [snapOn, setSnapOn] = useState(true);
  const [layers, setLayers] = useState<Layers>(DEFAULT_LAYERS);
  const [board, setBoard] = useState(false);
  const [selection, setSelection] = useState<Selection | null>(null);
  const [tab, setTab] = useState<Tab>("assistant");
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState<{ text: string; err?: boolean } | null>(null);
  const [saveState, setSaveState] = useState<SaveState>({ kind: "saved" });
  const [view, setView] = useState<"2d" | "3d" | "split">("2d");
  const [look, setLook] = useState<Look>(DEFAULT_LOOK);
  const [underlays, setUnderlays] = useState<Underlay[]>([]);
  const [concept, setConcept] = useState<{ prompt: string; available: boolean; reason: string; label: string } | null>(null);
  const [style, setStyle] = useState("modern_kerala");
  const [materials, setMaterials] = useState("");
  const [alternatives, setAlternatives] = useState<Alternative[]>([]);
  const [altNotes, setAltNotes] = useState<string[]>([]);
  const [showSetup, setShowSetup] = useState(false);
  const [problems, setProblems] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [fitSignal, setFitSignal] = useState(0);
  const [dwgOk, setDwgOk] = useState(false);
  useEffect(() => { api.health().then((h) => setDwgOk(h.dwg_export)).catch(() => undefined); }, []);

  const flash = (text: string, err = false) => { setToast({ text, err }); window.setTimeout(() => setToast(null), err ? 7000 : 3500); };

  const load = useCallback(async () => {
    try {
      const p = await api.project(projectId);
      setData(p);
      if (p.model.building.floors.length === 0 || p.model.plot.boundary.length < 3) setShowSetup(true);
    } catch (e) { setError((e as Error).message); }
  }, [projectId]);
  useEffect(() => { void load(); }, [load]);

  const handleError = async (e: unknown) => {
    if (e instanceof ApiError && e.status === 409) {
      setSaveState({ kind: "saved" });
      flash((e as Error).message.includes("Nothing to") ? (e as Error).message : "The project changed in another window — reloaded the latest revision.", true);
      await load();
      return;
    }
    // the server did not confirm the change: nothing was saved, the drawing shows the last saved state
    setSaveState({ kind: "error", message: (e as Error).message });
    flash((e as Error).message, true);
  };

  // reference underlays (imported DXF) for the 2D editor
  const refKey = data ? data.model.references.filter((r) => r.visible).map((r) => r.id).join(",") : "";
  useEffect(() => {
    if (!data || !refKey) { setUnderlays([]); return; }
    Promise.all(data.model.references.filter((r) => r.visible).map((r) => api.underlay(data.id, r.id)))
      .then(setUnderlays).catch((e) => flash(e.message, true));
  }, [refKey]); // eslint-disable-line react-hooks/exhaustive-deps

  /** Apply engine operations; records an undo step when the model changed. */
  const runOps = useCallback(async (ops: Record<string, unknown>[], label: string, strict = false, source = "editor"): Promise<boolean> => {
    if (!data) return false;
    setBusy(true);
    setSaveState({ kind: "saving" });
    try {
      const res = await api.ops(data.id, ops, data.revision, strict, source);
      setData(res);
      setSaveState({ kind: "saved" });
      const results = res.results ?? [];
      const okCount = results.filter((r) => r.ok).length;
      const failed = results.find((r) => !r.ok);
      const newErr = results.flatMap((r) => r.new_errors ?? []);
      if (failed) flash(failed.message, true);
      else if (newErr.length) flash(`${label}: applied, but it introduced ${newErr.length} geometry error(s) — ${newErr[0].message}`, true);
      else flash(results[results.length - 1]?.message ?? label);
      return okCount > 0 && !failed;
    } catch (e) { await handleError(e); return false; } finally { setBusy(false); }
  }, [data]); // eslint-disable-line react-hooks/exhaustive-deps

  const saveModel = useCallback(async (model: Model, _label: string, action = "model.update"): Promise<ProjectPayload | null> => {
    if (!data) return null;
    setBusy(true);
    setSaveState({ kind: "saving" });
    try {
      const res = await api.saveModel(data.id, model, data.revision, action);
      setData(res);
      setSaveState({ kind: "saved" });
      return res;
    } catch (e) { await handleError(e); return null; } finally { setBusy(false); }
  }, [data]); // eslint-disable-line react-hooks/exhaustive-deps

  /** Server-side undo / redo: the history survives refreshes and restarts. */
  const step = useCallback(async (dir: "undo" | "redo" | "restore_previous_version") => {
    if (!data || busy) return false;
    if (dir === "undo" && !data.history.can_undo) { flash("Nothing to undo.", true); return false; }
    if (dir === "redo" && !data.history.can_redo) { flash("Nothing to redo.", true); return false; }
    const label = dir === "undo" ? data.history.undo_label : data.history.redo_label;
    setBusy(true);
    setSaveState({ kind: "saving" });
    try {
      const res = dir === "undo" ? await api.undo(data.id, data.revision) : dir === "redo" ? await api.redo(data.id, data.revision)
        : await api.restorePrevious(data.id, data.revision);
      setData(res);
      setSaveState({ kind: "saved" });
      setSelection(null);
      flash(dir === "restore_previous_version" ? `Restored version ${res.restored_version?.number} (${res.restored_version?.label}). Undo is available.`
        : `${dir === "undo" ? "Undid" : "Redid"}: ${ACTION_LABEL[label ?? ""] ?? label ?? "change"}`);
      return true;
    } catch (e) { await handleError(e); return false; } finally { setBusy(false); }
  }, [data, busy]); // eslint-disable-line react-hooks/exhaustive-deps

  const saveAs = async () => {
    if (!data) return;
    const name = window.prompt("Save a copy of this project as", `${data.name} (copy)`);
    if (!name) return;
    setBusy(true);
    try {
      const copy = await api.duplicate(data.id, name);
      flash(`Saved as "${copy.name}".`);
      onOpenProject?.(copy.id);
    } catch (e) { await handleError(e); } finally { setBusy(false); }
  };

  const [generating, setGenerating] = useState(false);  // the options take a few seconds: the button says so
  const generate = async (model?: Model) => {
    if (!data) return;
    setBusy(true);
    setGenerating(true);
    try {
      const res = await api.generate(data.id, 3, Math.floor(Math.random() * 1e6), model);
      setAlternatives(res.alternatives);
      setAltNotes([...res.questions, ...res.conflicts]);
      if (!res.alternatives.length) flash(res.questions[0] ?? res.conflicts[0] ?? "No layout could be generated.", true);
      else flash(`Generated ${res.alternatives.length} option(s). Pick one in the left panel.`);
    } catch (e) { await handleError(e); } finally { setBusy(false); setGenerating(false); }
  };

  const useAlternative = async (alt: Alternative) => {
    const res = await saveModel(alt.model, `Use ${alt.label}`, "generate.select");
    if (res) {
      await api.saveVersion(res.id, `${alt.label} selected`).catch(() => undefined);
      setFloorIdx(0); setSelection(null); setFitSignal((n) => n + 1);
      flash(`${alt.label} applied and saved as a version.`);
    }
  };

  const doExport = async (kind: "dxf" | "dwg" | "pdf" | "csv" | "ifc", units?: "m" | "mm") => {
    if (!data) return;
    setBusy(true);
    setExportOpen(false);
    try {
      const art = await api.exportFile(data.id, kind, units);
      await downloadArtifact(art);
      await load();
      flash(`${kind.toUpperCase()} exported from revision ${art.revision} and downloaded.`);
    } catch (e) { await handleError(e); } finally { setBusy(false); }
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t.closest("input, textarea, select")) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); void step(e.shiftKey ? "redo" : "undo"); }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") { e.preventDefault(); void step("redo"); }
      else if ((e.key === "Delete" || e.key === "Backspace") && selection && data) {
        e.preventDefault();
        const fid = data.model.building.floors[floorIdx]?.id;
        const op = selection.kind === "room" ? { op: "delete_room", room_id: selection.id } : selection.kind === "opening" ? { op: "delete_opening", opening_id: selection.id } : { op: "delete_entity", entity_id: selection.id };
        void runOps([{ ...op, floor_id: fid }], "Delete");
        setSelection(null);
      } else if (e.key === "Escape") { setSelection(null); setTool("select"); }
      else if (!e.ctrlKey && !e.metaKey && !e.altKey) {
        const keys: Record<string, Tool> = { v: "select", h: "pan", r: "room", d: "door", w: "window", m: "dimension", t: "text" };
        if (keys[e.key.toLowerCase()]) setTool(keys[e.key.toLowerCase()]);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [step, selection, data, floorIdx, runOps]);

  const errorIds = useMemo(() => new Set((data?.analysis.issues ?? []).filter((i) => i.severity === "error").flatMap((i) => i.entity_ids)), [data]);

  if (error) return <div className="center-screen"><div className="card col"><div className="notice err" role="alert">{error}</div><button className="btn" onClick={onExit}>Back to projects</button></div></div>;
  if (!data) return <div className="center-screen"><div className="thinking"><i /><i /><i /> Loading project</div></div>;

  const model = data.model;
  const units = model.project.display_units;
  const floor = model.building.floors[Math.min(floorIdx, model.building.floors.length - 1)];
  const dfloor = data.analysis.derived.floors[Math.min(floorIdx, data.analysis.derived.floors.length - 1)];
  const errors = data.analysis.issues.filter((i) => i.severity === "error").length;
  const warnings = data.analysis.issues.filter((i) => i.severity === "warning").length;
  const artifacts = data.artifacts;
  const t = data.analysis.derived.totals;
  const roomCount = model.building.floors.reduce((n, f) => n + f.rooms.length, 0);

  return (
    <div className="shell">
      {board && <PresentationBoard model={data.model} derived={data.analysis.derived} onClose={() => setBoard(false)} />}
      <header className="toolbar">
        <button className="btn ghost sm" onClick={onExit}>← My house plans</button>
        <span className="brand-mark" aria-hidden>P</span>
        <ProjectName name={model.project.name} busy={busy} onRename={(n) => { const m = structuredClone(model); m.project.name = n; void saveModel(m, "Rename"); }} />
        <button className="btn ghost sm" onClick={() => setShowSetup(true)} title="Edit project setup">Setup</button>
        <button className="btn ghost sm" onClick={() => setProblems(true)}>Site problems</button>
        {model.project.is_sample_data && <span className="chip info">Sample data</span>}
        <div className="divider" />
        <div className="seg" role="group" aria-label="Display units">
          {(["ft-in", "m"] as const).map((u) => (
            <button key={u} aria-pressed={units === u} disabled={busy}
              onClick={() => { if (u !== units) { const m = structuredClone(model); m.project.display_units = u; void saveModel(m, "Change units"); } }}>{u === "ft-in" ? "ft-in" : "m"}</button>
          ))}
        </div>
        <button className="btn sm" disabled={busy || !data.history.can_undo} onClick={() => void step("undo")}
          title={data.history.undo_label ? `Undo ${ACTION_LABEL[data.history.undo_label] ?? data.history.undo_label} (Ctrl+Z)` : "Nothing to undo"}>Undo</button>
        <button className="btn sm" disabled={busy || !data.history.can_redo} onClick={() => void step("redo")} title="Redo (Ctrl+Y)">Redo</button>
        <button className="btn sm ghost" disabled={busy} onClick={() => void saveAs()} title="Save a copy as a new project">Save as…</button>
        <span className={"tiny " + (saveState.kind === "error" ? "" : "muted")} style={saveState.kind === "error" ? { color: "var(--red)" } : undefined} aria-live="polite" data-testid="save-status">
          {saveState.kind === "saving" ? "Saving…" : saveState.kind === "error" ? `Not saved: ${saveState.message.slice(0, 60)}` : `Saved · rev ${data.revision}`}
        </span>
        {saveState.kind === "error" && <button className="btn sm" onClick={() => { setSaveState({ kind: "saved" }); void load(); }}>Reload saved</button>}
        <div className="divider" />
        <div className="seg" role="group" aria-label="View">
          {([["2d", "2D"], ["3d", "3D"], ["split", "Split"]] as const).map(([k, l]) => <button key={k} aria-pressed={view === k} onClick={() => setView(k)}>{l}</button>)}
        </div>
        <div className="spacer" />
        <button className={"chip " + (roomCount === 0 ? "" : errors ? "err" : warnings ? "warn" : "ok")} style={{ border: 0, cursor: "pointer" }} onClick={() => setTab("validation")}>
          <span className="dot" />{roomCount === 0 ? "No layout yet" : errors ? `${errors} errors` : "Geometry valid"}{roomCount && warnings ? ` · ${warnings} warnings` : ""}
        </button>
        {onEasy && <button className="btn sm" onClick={onEasy}>Easy mode</button>}
        <button className="btn sm" disabled={busy} onClick={() => void generate()}>{generating ? "Generating…" : "Generate options"}</button>
        <div style={{ position: "relative" }}>
          <button className="btn primary sm" onClick={() => setExportOpen((o) => !o)} aria-expanded={exportOpen}>Export</button>
          {exportOpen && (
            <div className="menu" onMouseLeave={() => setExportOpen(false)}>
              {errors > 0 && <div className="notice err tiny" style={{ marginBottom: 6 }}>The drawing has {errors} geometry error(s). Exports will show them as drawn.</div>}
              <button className="list-item" style={{ border: 0, background: "transparent", width: "100%" }} disabled={busy} onClick={() => void doExport("pdf")}>
                <strong>PDF</strong><span className="tiny muted">A3 permit sheet (elevation, section A-A, plan, site plan) + review report</span></button>
              <button className="list-item" style={{ border: 0, background: "transparent", width: "100%" }} disabled={busy} onClick={() => void doExport("dxf", "m")}>
                <strong>DXF (metres)</strong><span className="tiny muted">editable CAD with A3 permit layout, {getCadVersion()} format</span></button>
              <button className="list-item" style={{ border: 0, background: "transparent", width: "100%" }} disabled={busy} onClick={() => void doExport("dxf", "mm")}>
                <strong>DXF (millimetres)</strong><span className="tiny muted">same drawing in mm units</span></button>
              <button className="list-item" style={{ border: 0, background: "transparent", width: "100%" }} disabled={busy} onClick={() => setBoard(true)}>
                <strong>Client presentation (images)</strong><span className="tiny muted">3D views, elevations, furnished plans and a board, as PNG</span></button>
              <button className="list-item" style={{ border: 0, background: "transparent", width: "100%" }} disabled={busy} onClick={() => void doExport("ifc")}>
                <strong>IFC (open BIM)</strong><span className="tiny muted">walls, doors, windows, slabs, rooms - for Bonsai / BlenderBIM, That Open, Pascal</span></button>
              <button className="list-item" style={{ border: 0, background: "transparent", width: "100%" }} disabled={busy || !dwgOk} onClick={() => void doExport("dwg", "m")}
                title={dwgOk ? "AutoCAD 2000 DWG" : "Needs the free ODA File Converter installed on the server"}>
                <strong>DWG</strong><span className="tiny muted">{dwgOk ? "AutoCAD 2000 format" : "unavailable: install ODA File Converter on the server"}</span></button>
              <label className="field tiny" style={{ margin: "4px 8px" }}>DXF version
                <select className="input" defaultValue={getCadVersion()} onChange={(e) => setCadVersion(e.target.value as CadVersion)}>
                  {CAD_VERSIONS.map(([v, label]) => <option key={v} value={v}>{label}</option>)}
                </select></label>
              {!dwgOk && <p className="tiny muted" style={{ margin: "0 8px" }}>For a .dwg, open the DXF in AutoCAD and Save As DWG.</p>}
              {artifacts.length > 0 && <div className="section-title" style={{ margin: "8px 8px 4px" }}>Previous exports</div>}
              {artifacts.slice(0, 6).map((a: ArtifactT) => (
                <button key={a.id} className="list-item tiny" style={{ border: 0, background: "transparent", width: "100%" }} onClick={() => void downloadArtifact(a).catch((e) => flash(e.message, true))}>
                  <span className="mono">{a.kind.toUpperCase()}</span><span className="grow">rev {a.revision}{a.revision === data.revision ? " (current)" : ""}</span><span className="mono muted">{a.sha256.slice(0, 8)}</span>
                </button>
              ))}
              <p className="tiny muted" style={{ margin: 8 }}>Preliminary drawings. Not submission-ready until professionally reviewed and authenticated.</p>
            </div>
          )}
        </div>
        <AccountMenu />
      </header>

      <div className="workspace">
        <aside className="panel left" aria-label="Project navigation">
          <div className="panel-section col">
            <div className="row"><div className="section-title grow" style={{ margin: 0 }}>Floors</div>
              <button className="btn sm" disabled={busy} onClick={() => void runOps([{ op: "add_floor", name: model.building.floors.length === 1 ? "First Floor" : `Floor ${model.building.floors.length}` }], "Add floor").then(() => setFloorIdx(model.building.floors.length))}>Add</button></div>
            {model.building.floors.map((f, i) => (
              <div key={f.id} className={"list-item" + (i === floorIdx ? " active" : "")} onClick={() => { setFloorIdx(i); setSelection(null); }}>
                <span className="grow">{f.name}</span><span className="tiny mono muted">{formatArea(data.analysis.derived.floors[i]?.areas.total_builtup ?? 0, units)}</span>
                {i > 0 && <button className="btn sm ghost danger" aria-label={`Delete ${f.name}`} disabled={busy}
                  onClick={(e) => { e.stopPropagation(); if (window.confirm(`Delete ${f.name}?`)) { void runOps([{ op: "delete_floor", floor_id: f.id }], "Delete floor"); setFloorIdx(0); } }}>✕</button>}
              </div>
            ))}
          </div>
          <div className="panel-section col">
            <div className="section-title">Layers</div>
            {(Object.keys(layers) as (keyof Layers)[]).map((k) => (
              <label key={k} className="check"><input type="checkbox" checked={!!layers[k]} onChange={(e) => setLayers({ ...layers, [k]: e.target.checked })} />{k === "areas" ? "clear-area outlines" : k}</label>
            ))}
            <label className="check"><input type="checkbox" checked={snapOn} onChange={(e) => setSnapOn(e.target.checked)} />snap to grid module</label>
          </div>
          <div className="panel-section col" style={{ gap: 2 }}>
            <div className="section-title">Rooms on {floor.name}</div>
            {dfloor.rooms.map((r) => (
              <div key={r.id} className={"list-item" + (selection?.id === r.id ? " active" : "")} onClick={() => { setSelection({ kind: "room", id: r.id }); setTab("properties"); }}>
                <span className="grow small">{r.name}{r.locked ? " 🔒" : ""}</span><span className="tiny mono muted">{r.valid ? formatArea(r.clear_area, units) : "invalid"}</span>
              </div>
            ))}
            <div className="row small" style={{ marginTop: 6 }}><span className="muted">Total built-up</span><span className="spacer" /><span className="mono">{formatArea(t.builtup, units)}</span></div>
            <div className="row small"><span className="muted">Carpet</span><span className="spacer" /><span className="mono">{formatArea(t.carpet, units)}</span></div>
            {t.coverage_ratio != null && <div className="row small"><span className="muted">Coverage / FAR</span><span className="spacer" /><span className="mono">{(t.coverage_ratio * 100).toFixed(1)}% / {t.far?.toFixed(2)}</span></div>}
          </div>
          <div className="panel-section col">
            <div className="row"><div className="section-title grow" style={{ margin: 0 }}>Design alternatives</div>
              {alternatives.length > 0 && <button className="btn sm ghost" onClick={() => { setAlternatives([]); setAltNotes([]); }}>Clear</button>}</div>
            {altNotes.map((n, i) => <div key={i} className="notice tiny">{n}</div>)}
            {alternatives.length === 0 && <span className="small muted">Use “Generate options” or ask the assistant for alternatives.</span>}
            {alternatives.map((a) => (
              <div key={a.label} className="alt-card">
                <PlanThumbnail floor={a.derived.floors[0]} plot={a.derived.plot.boundary} width={220} height={130} />
                <div className="row small"><strong>{a.label}</strong><span className="spacer" /><span className={"chip " + (a.errors ? "err" : "ok")}>{a.errors ? `${a.errors} err` : `${a.warnings} warn`}</span></div>
                <div className="tiny muted">{formatArea(a.derived.totals.builtup, units)} built-up</div>
                {a.conflicts.map((c, i) => <div key={i} className="tiny muted">{c}</div>)}
                <button className="btn sm" disabled={busy} onClick={() => void useAlternative(a)}>Use this option</button>
              </div>
            ))}
          </div>
        </aside>

        <main className="center" style={view === "split" ? { display: "grid", gridTemplateRows: "1fr 1fr" } : undefined}>
          {view !== "3d" && (dfloor ? (
            <div style={{ position: "relative", minHeight: 0, height: view === "split" ? undefined : "100%" }}>
              <CadCanvas floor={dfloor} modelFloor={floor} plot={data.analysis.derived.plot.boundary} setbackRect={setbackRect(model)}
                layers={layers} units={units} tool={tool} snapOn={snapOn} selection={selection} errorIds={errorIds} busy={busy}
                onSelect={(s) => { setSelection(s); if (s) setTab("properties"); }} onOps={(ops, label) => void runOps(ops, label, true)} onTool={setTool} fitSignal={fitSignal}
                site={data.analysis.derived.site} underlays={underlays} />
            </div>
          ) : <div className="center-screen">No floor</div>)}
          {view !== "2d" && (
            <div style={{ position: "relative", minHeight: 0, height: view === "split" ? undefined : "100%", borderTop: view === "split" ? "1px solid var(--line-strong)" : undefined }}>
              {roomCount ? <House3D model={model} derived={data.analysis.derived} look={look} onSnapshot={(url) => {
                const a = document.createElement("a"); a.href = url; a.download = `${data.name}_3d_preview_r${data.revision}.png`; a.click();
              }} /> : <div className="center-screen">Generate or draw a floor plan to see the 3D preview.</div>}
            </div>
          )}
        </main>

        <aside className="panel right" aria-label="Assistant and properties">
          <div className="tabs" role="tablist">
            {([["assistant", "Assistant"], ["properties", "Properties"], ["site", "Site"], ["quantities", "Quantities"], ["visualize", "Visualize"],
              ["validation", `Validation${errors ? ` (${errors})` : ""}`], ["rules", "Rules"], ["review", "Review"], ["history", "History"]] as [Tab, string][]).map(([k, l]) => (
              <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{l}</button>
            ))}
          </div>
          {tab === "assistant" ? (
            <div style={{ flex: 1, minHeight: 0 }}>
              <AssistantPanel projectId={data.id} busy={busy} onHistory={step}
                onApplyOps={(ops, label) => runOps(ops, label, true, "assistant")}
                onUseAlternative={useAlternative}
                onRequirements={async (upd, plot) => {
                  const m = structuredClone(model);
                  if (upd) Object.assign(m.requirements, upd);
                  if (plot) m.plot = plot;
                  await saveModel(m, plot ? "Update site details" : "Update requirements");
                  if (plot) setFitSignal((n) => n + 1);
                }} />
            </div>
          ) : (
            <div className="tab-body">
              {tab === "properties" && <Inspector model={model} floor={floor} derived={dfloor} selection={selection} units={units} busy={busy}
                onOps={(ops, label) => void runOps(ops, label)} onSelect={setSelection} />}
              {tab === "validation" && <ChecksCard analysis={data.analysis} busy={busy} onOps={(ops) => runOps(ops, "Suggested fix")} />}
              {tab === "validation" && <ValidationPanel analysis={data.analysis} floors={model.building.floors} onFloor={setFloorIdx}
                onSelect={(s) => { setSelection(s); }} />}
              {tab === "rules" && <RulesPanel analysis={data.analysis} />}
              {tab === "site" && <SitePanel data={data} busy={busy} onOps={(ops, label) => runOps(ops, label)} onPayload={setData} flash={flash} />}
              {tab === "quantities" && <QuantitiesPanel data={data} busy={busy} onSaveModel={saveModel} flash={flash} />}
              {tab === "visualize" && (
                <div className="col" style={{ gap: 12 }}>
                  <div className="card flat col">
                    <div className="section-title">3D preview (from the drawing model)</div>
                    <p className="small muted" style={{ margin: 0 }}>The 3D view is built from the same walls, openings, stairs and floors as the CAD drawing and updates after every edit.</p>
                    <button className="btn" onClick={() => setView(view === "2d" ? "split" : view)}>Show 3D</button>
                    <label className="field">Roof form (indicative)
                      <select className="input" value={model.building.roof.kind} disabled={busy} onChange={(e) => { const m = structuredClone(model); m.building.roof.kind = e.target.value as Model["building"]["roof"]["kind"]; void saveModel(m, "Roof form"); }}>
                        <option value="flat">Flat with parapet</option><option value="gable">Gable (sloped)</option><option value="hip">Hip (sloped)</option></select></label>
                    <div className="row">
                      {([["wall", "Walls"], ["roof", "Roof"], ["floor", "Floors"]] as const).map(([k, l]) => (
                        <label key={k} className="field">{l}<input type="color" value={look[k]} onChange={(e) => setLook({ ...look, [k]: e.target.value })} /></label>
                      ))}
                    </div>
                  </div>
                  <div className="card flat col">
                    <div className="section-title">Conceptual image</div>
                    <label className="field">Style
                      <select className="input" value={style} onChange={(e) => setStyle(e.target.value)}>
                        <option value="modern_kerala">Modern tropical</option><option value="traditional_kerala">Traditional, tiled roof</option>
                        <option value="contemporary_minimal">Contemporary minimalist</option><option value="flat_roof">Flat roof</option>
                        <option value="sloped_roof">Sloped roof</option><option value="budget">Budget-conscious</option></select></label>
                    <label className="field">Materials and colours<input className="input" value={materials} placeholder="e.g. laterite walls, clay roof tiles, teak" onChange={(e) => setMaterials(e.target.value)} /></label>
                    <button className="btn" onClick={async () => { try { setConcept(await api.concept(data.id, style, materials, "exterior")); } catch (e) { flash((e as Error).message, true); } }}>Prepare concept image</button>
                    {concept && (
                      <>
                        {!concept.available && <div className="notice small">{concept.reason}</div>}
                        <div className="small"><strong>{concept.label}</strong></div>
                        <textarea className="input small" rows={5} readOnly value={concept.prompt} aria-label="Concept image prompt" />
                        <button className="btn sm" onClick={() => void navigator.clipboard.writeText(concept.prompt).then(() => flash("Prompt copied."))}>Copy prompt</button>
                      </>
                    )}
                  </div>
                </div>
              )}
              {tab === "review" && <ReviewPanel data={data} busy={busy} onUpdate={async (item, status, note) => {
                setBusy(true);
                try { setData(await api.review(data.id, item, status, note, data.revision)); } catch (e) { await handleError(e); } finally { setBusy(false); }
              }} />}
              {tab === "history" && <HistoryPanel data={data} busy={busy} onRestore={async (vid) => {
                setBusy(true);
                try { setData(await api.restoreVersion(data.id, vid)); setFitSignal((n) => n + 1); flash("Version restored. Undo is available."); } catch (e) { await handleError(e); } finally { setBusy(false); }
              }} />}
            </div>
          )}
        </aside>
      </div>

      {problems && <SiteProblems projectId={data.id} derived={data.analysis.derived} onClose={() => setProblems(false)} />}
      {showSetup && <SetupDialog model={model} busy={busy} onClose={() => setShowSetup(false)}
        onSave={async (m, gen) => {
          const res = await saveModel(m, "Edit project setup");
          if (res) { setShowSetup(false); setFitSignal((n) => n + 1); if (gen) await generate(res.model); }
        }} />}
      {toast && <div className={"toast" + (toast.err ? " err" : "")} role="status">{toast.text}</div>}
    </div>
  );
}
