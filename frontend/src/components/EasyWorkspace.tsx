import { useCallback, useEffect, useState } from "react";
import { AccountMenu } from "./AccountMenu";
import { CostCard } from "./CostCard";
import { EasyHistory } from "./EasyHistory";
import { PanchayatReady, type FixTarget } from "./PanchayatReady";
import { TraceDrawing } from "./TraceDrawing";
import { api, ApiError, CAD_VERSIONS, downloadArtifact, fileToBase64, getCadVersion, getPaper, PAPERS, setCadVersion, setPaper,
  type CadVersion, type Paper, type ServiceKind } from "../api";
import { fmt, place, SUGGESTIONS, useLang, type Key } from "../i18n";
import { MEP_NAMES, mepCounts, mepLayout } from "../mep";
import { EstimateCard } from "./EstimateCard";
import { PermitCard } from "./PermitCard";
import type { Alternative, Derived, DerivedRoom, DrawingReading, Model, Pack, ProjectPayload, Side, XY } from "../types";
import { formatArea, formatLength } from "../units";
import { AssistantPanel } from "./Assistant";
import { CadCanvas, type Selection } from "./CadCanvas";
import { House3D, SCHEMES, storedScheme, storeScheme } from "./House3D";
import { ChecksCard } from "./ChecksCard";
import { VastuCard, vastuShort } from "./VastuCard";
import { RoomSizesCard } from "./RoomSizesCard";
import { ProjectName } from "./ProjectName";
import { ApprovedDrawing } from "./ApprovedDrawing";
import { SiteProblems } from "./SiteProblems";
import { SourceView } from "./SourceView";
import { PresentationBoard } from "./PresentationBoard";
import { MapCard } from "./MapCard";
import { MeasuredPlot, type ShapeResult } from "./PlotShape";
import { DEFAULT_LAYERS, PlanThumbnail } from "./PlanDrawing";
import { FURNITURE, inRing, type PlacedItem } from "../house3d";
import { LengthInput } from "./Inspector";
import { Tour, tourSeen, type TourStep } from "./Tour";

// the first-time guide: the real controls, one bubble each (English, Malayalam)
const TOUR: TourStep[] = [
  { at: ".easy-rail, .easy-steps", title: ["Your plan, step by step", "ഘട്ടം ഘട്ടമായി നിങ്ങളുടെ പ്ലാൻ"],
    text: ["Site, House, Changes, Colours and Drawings. Open a step to change it; Drawings has the PDF for the Panchayat and the CAD file for your engineer.",
      "സൈറ്റ്, വീട്, മാറ്റങ്ങൾ, നിറങ്ങൾ, ഡ്രോയിംഗുകൾ. മാറ്റം വരുത്താൻ ഒരു ഘട്ടം തുറക്കുക; ഡ്രോയിംഗുകളിൽ പഞ്ചായത്തിനുള്ള PDF-ഉം എഞ്ചിനീയർക്കുള്ള CAD ഫയലും ഉണ്ട്."] },
  { at: ".easy-view-switch", title: ["Plan or 3D", "പ്ലാൻ അല്ലെങ്കിൽ 3D"],
    text: ["Switch between the drawing and the house in 3D. In 3D you can walk inside and see the sun at any time of day.",
      "ഡ്രോയിംഗും 3D വീടും തമ്മിൽ മാറാം. 3D-യിൽ വീടിനുള്ളിലൂടെ നടക്കാം, ഏത് സമയത്തെയും വെയിൽ കാണാം."] },
  { at: ".easy-view", title: ["Tap a room to change it", "മുറി മാറ്റാൻ അതിൽ തൊടുക"],
    text: ["Make it bigger or smaller, rename it, swap it with another room or add furniture. Every change can be undone.",
      "വലുതാക്കാം, ചെറുതാക്കാം, പേര് മാറ്റാം, മറ്റൊരു മുറിയുമായി മാറ്റാം, ഫർണിച്ചർ ചേർക്കാം. ഏത് മാറ്റവും തിരിച്ചെടുക്കാം."] },
  { at: ".toolbar-tools", title: ["Undo, and problems on site", "തിരിച്ചെടുക്കലും സൈറ്റ് പ്രശ്നങ്ങളും"],
    text: ["Undo takes back the last change. Site problems: note what you find on the building site, with photos, for the contractor.",
      "‘തിരിച്ചെടുക്കുക’ അവസാനത്തെ മാറ്റം മാറ്റും. ‘സൈറ്റ് പ്രശ്നങ്ങൾ’: നിർമ്മാണ സ്ഥലത്ത് കണ്ടത് ഫോട്ടോ സഹിതം കോൺട്രാക്ടർക്കായി കുറിച്ചുവെക്കാം."] },
  { at: ".easy-shell .account", title: ["Language and settings", "ഭാഷയും ക്രമീകരണങ്ങളും"],
    text: ["English or മലയാളം, your profile, and this guide again are in this menu.",
      "English / മലയാളം, നിങ്ങളുടെ പ്രൊഫൈൽ, ഈ ഗൈഡ് വീണ്ടും: എല്ലാം ഈ മെനുവിൽ."] },
];

const FT = 304.8;
const COMMON_SETBACKS = { front: 3000, rear: 1500, left: 1200, right: 1000 };

const ic = (d: React.ReactNode) => <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden>{d}</svg>;
// the left rail on wide screens: one button per panel, like a drawing program's tool bar
const RAIL: [number, Key, React.ReactNode][] = [
  [1, "railSite", ic(<><path d="M4 5h16v14H4z" /><path d="M8 9h8v6H8z" strokeDasharray="2 2" /></>)],
  [2, "railHouse", ic(<><path d="M4 11l8-7 8 7" /><path d="M6 10v10h12V10" /><path d="M10 20v-5h4v5" /></>)],
  [3, "railChanges", ic(<><path d="M4 20h4L19 9l-4-4L4 16z" /><path d="M13 7l4 4" /></>)],
  [5, "railColours", ic(<><rect x="4" y="4" width="7" height="7" /><rect x="13" y="4" width="7" height="7" /><rect x="4" y="13" width="7" height="7" /><rect x="13" y="13" width="7" height="7" /></>)],
  [4, "railDrawings", ic(<><path d="M6 3h9l4 4v14H6z" /><path d="M12 10v7" /><path d="M9 14l3 3 3-3" /></>)],
];

function Stepper({ label, value, min = 0, max = 8, onChange }: { label: string; value: number; min?: number; max?: number; onChange: (v: number) => void }) {
  return (
    <div className="row" style={{ justifyContent: "space-between" }}>
      <span>{label}</span>
      <div className="row" style={{ gap: 4 }}>
        <button className="btn icon" aria-label={`${label} minus`} disabled={value <= min} onClick={() => onChange(value - 1)}>−</button>
        <strong className="mono" style={{ width: 28, textAlign: "center" }} aria-label={label}>{value}</strong>
        <button className="btn icon" aria-label={`${label} plus`} disabled={value >= max} onClick={() => onChange(value + 1)}>+</button>
      </div>
    </div>
  );
}

function num(v: string): number | null {
  const n = parseFloat(v);
  return Number.isFinite(n) ? n : null;
}

export function EasyWorkspace({ projectId, onExit, onAdvanced }: { projectId: string; onExit: () => void; onAdvanced: () => void }) {
  const [lang, , t] = useLang();
  const [data, setData] = useState<ProjectPayload | null>(null);
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState<"saved" | "saving" | "error">("saved");
  const [toast, setToast] = useState<{ text: string; err?: boolean } | null>(null);
  const [open, setOpen] = useState(1);
  const [view, setView] = useState<"2d" | "3d" | "source">("2d");
  const [problems, setProblems] = useState(false);
  const [tour, setTour] = useState(false);
  useEffect(() => {  // the guide, once, after the plan has drawn; again when asked from the account menu
    const t0 = tourSeen() ? 0 : window.setTimeout(() => setTour(true), 900);
    const again = () => setTour(true);
    window.addEventListener("kbp-tour", again);
    return () => { window.clearTimeout(t0); window.removeEventListener("kbp-tour", again); };
  }, []);
  const [selection, setSelection] = useState<Selection | null>(null);
  const [packs, setPacks] = useState<Pack[]>([]);
  const [vision, setVision] = useState(false);
  const [options, setOptions] = useState<Alternative[]>([]);
  const [others, setOthers] = useState<Alternative[] | null>(null);  // "show me other plans"
  const [board, setBoard] = useState(false);
  const [furnOn, setFurnOn] = useState(() => { try { return localStorage.getItem("kbp.furniture") !== "0"; } catch { return true; } });
  const [mepOn, setMepOn] = useState(false);
  const toggleFurn = () => setFurnOn((v) => { try { localStorage.setItem("kbp.furniture", v ? "0" : "1"); } catch { /* private window */ } return !v; });
  const [designNote, setDesignNote] = useState("");
  const [fit, setFit] = useState(0);
  const [cad, setCad] = useState<CadVersion>(getCadVersion);
  const [paper, setPaperState] = useState<Paper>(getPaper);
  const [floorIdx, setFloorIdx] = useState(0);
  const [scheme, setScheme] = useState(storedScheme);
  const flash = (text: string, err = false) => { setToast({ text, err }); window.setTimeout(() => setToast(null), err ? 7000 : 3500); };

  const load = useCallback(async () => {
    const p = await api.project(projectId);
    setData(p);
    return p;
  }, [projectId]);
  useEffect(() => {
    load().then((p) => setOpen(p.model.building.floors.some((f) => f.rooms.length) ? 3 : p.model.plot.boundary.length >= 3 ? 2 : 1))
      .catch((e) => flash(e.message, true));
    api.jurisdictions().then(setPacks).catch(() => undefined);
    api.health().then((h) => setVision(h.vision)).catch(() => undefined);
  }, [load]);

  const guard = async <T,>(fn: () => Promise<T>): Promise<T | null> => {
    setBusy(true);
    setSaving("saving");
    try {
      const r = await fn();
      setSaving("saved");
      return r;
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) { await load(); setSaving("saved"); flash("Reloaded the latest version.", true); return null; }
      setSaving("error");
      flash((e as Error).message, true);
      return null;
    } finally { setBusy(false); }
  };
  const saveModel = (m: Model) => guard(async () => { const r = await api.saveModel(projectId, m, data!.revision); setData(r); return r; });
  const runOps = async (ops: Record<string, unknown>[], strict = true) => {
    const r = await guard(() => api.ops(projectId, ops, data!.revision, strict, "assistant"));
    if (!r) return false;
    setData(r);
    const failed = r.results?.find((x) => !x.ok);
    flash(failed ? failed.message : r.results?.[r.results.length - 1]?.message ?? t("done"), !!failed);
    return !failed;
  };
  const history = async (a: "undo" | "redo" | "restore_previous_version") => {
    const r = await guard(() => a === "undo" ? api.undo(projectId, data!.revision) : a === "redo" ? api.redo(projectId, data!.revision) : api.restorePrevious(projectId, data!.revision));
    if (r) { setData(r); setFit((n) => n + 1); }
    return !!r;
  };

  if (!data) return <div className="center-screen"><div className="thinking"><i /><i /><i /></div></div>;
  const model = data.model;
  const hasPlot = model.plot.boundary.length >= 3 && !!model.plot.road_side;
  const hasHouse = model.building.floors.some((f) => f.rooms.length > 0);
  const source = data.artifacts.find((a) => a.kind === "source");  // newest upload first
  const derived = data.analysis.derived;
  const pack = packs.find((p) => p.code === model.plot.jurisdiction);
  const fi = Math.min(floorIdx, model.building.floors.length - 1);
  const selRoom = selection?.kind === "room" ? derived.floors[fi]?.rooms.find((r) => r.id === selection.id) : undefined;

  // "I don't like this plan": three other layouts for the same plot and rooms, side by side
  const showOthers = async () => {
    setOthers([]);
    const res = await guard(() => api.generate(projectId, 3, Math.floor(Math.random() * 1e6), model));
    if (!res || !res.alternatives.length) { setOthers(null); if (res) flash(res.questions[0] ?? res.conflicts[0] ?? t("noFit"), true); return; }
    setOthers(res.alternatives);
  };
  const useOption = async (alt: Alternative) => {
    const r = await saveModel(alt.model);
    if (r) {
      await api.saveVersion(projectId, `${alt.label} chosen`).catch(() => undefined);
      setOptions([]);
      setOthers(null);
      setOpen(3);
      setFit((n) => n + 1);
      flash(`${alt.label} ✓`);
    }
  };

  const fix = (f: FixTarget) => {
    if (f === "profile") { window.location.hash = "#/profile"; return; }
    if (f === "step1" || f === "step2" || f === "step3") { setOpen(Number(f.slice(4))); return; }
    const el = document.getElementById(f === "details" ? "title-details" : f === "estimate" ? "estimate-card" : "rule-toggle");
    if (el instanceof HTMLDetailsElement) el.open = true;
    el?.scrollIntoView({ behavior: "smooth", block: "start" });
    el?.querySelector<HTMLElement>("input, select, button")?.focus({ preventScroll: true });
  };
  const download = async (kind: "pdf" | "dxf" | "package" | "csv" | "ifc" | "svg" | "predcr") => {
    const art = await guard(() => api.exportFile(projectId, kind, kind === "dxf" ? "m" : undefined));
    if (art) { await downloadArtifact(art); await load(); }
  };

  return (
    <div className="shell easy-shell">
      {problems && <SiteProblems projectId={projectId} derived={derived} onClose={() => setProblems(false)} />}
      {tour && <Tour steps={TOUR} onClose={() => setTour(false)} />}
      {board && <PresentationBoard model={model} derived={derived} onClose={() => setBoard(false)} />}
      <header className="toolbar">
        <button className="btn ghost sm" onClick={onExit}>← {t("back")}</button>
        <span className="brand-mark" aria-hidden>P</span>
        <ProjectName name={model.project.name} busy={busy} onRename={(n) => { const m = structuredClone(model); m.project.name = n; void saveModel(m); }} />
        <span className="tiny save-status" data-testid="save-status" style={{ color: saving === "error" ? "var(--red)" : "var(--ink-3)" }}>
          {saving === "saving" ? t("saving") : saving === "error" ? "Not saved" : `${t("saved")} · rev ${data.revision}`}</span>
        <div className="spacer" />
        <div className="toolbar-tools">
        <div className="seg undo-redo" role="group" aria-label={`${t("undo")} / ${t("redo")}`}>
          <button disabled={busy || !data.history.can_undo} onClick={() => void history("undo")}><span aria-hidden>↶ </span>{t("undo")}</button>
          <button disabled={busy || !data.history.can_redo} onClick={() => void history("redo")}>{t("redo")}<span aria-hidden> ↷</span></button>
        </div>
        <button className="btn sm" onClick={() => setProblems(true)}><span aria-hidden>⚑ </span>{t("siteProblems")}</button>
        <button className="btn sm ghost" onClick={onAdvanced}>{t("advanced")}</button>
        </div>
        <AccountMenu />
      </header>
      <div className={"easy" + (open === 0 ? " panel-closed" : "")}>
        <nav className="easy-rail" aria-label={t("railNav")}>
          {RAIL.map(([n, key, icon]) => (
            <button key={n} aria-pressed={open === n} onClick={() => setOpen(open === n ? 0 : n)}>{icon}<span>{t(key)}</span></button>
          ))}
          <button disabled={!hasHouse} onClick={() => { window.location.hash = `#/pictures/${projectId}`; }}>
            {ic(<><rect x="3" y="5" width="18" height="14" /><path d="M3 16l5-5 4 4 3-3 6 6" /><circle cx="16" cy="9" r="1.5" /></>)}<span>{t("railPictures")}</span></button>
        </nav>
        <aside className="easy-steps">
          <StepCard n={1} open={open === 1} onToggle={() => setOpen(open === 1 ? 0 : 1)} t={t} title="step1" done={hasPlot}>
            <PlotStep model={model} pack={pack} busy={busy} t={t} vision={vision} projectId={projectId} revision={data.revision}
              onSave={async (m) => { const r = await saveModel(m); if (r) { setFit((n) => n + 1); setOpen(2); } }}
              onPayload={(p) => { setData(p); setFit((n) => n + 1); }} flash={flash}
              onApplied={(p, rooms) => { setData(p); setFit((n) => n + 1); setOpen(rooms ? 3 : 2); }} />
            <MapCard model={model} busy={busy} onSave={saveModel} labels={{ title: t("location"), useMyLocation: t("useMyLocation") }} />
          </StepCard>
          <StepCard n={2} open={open === 2} onToggle={() => setOpen(open === 2 ? 0 : 2)} t={t} title="step2" done={hasHouse}>
            {!hasPlot ? <div className="notice">{t("needPlotFirst")}</div> : (
              <HouseStep model={model} busy={busy} t={t} options={options} units={model.project.display_units} note={designNote}
                onDesign={async (m) => {
                  const saved = await saveModel(m);
                  if (!saved) return;
                  const res = await guard(() => api.generate(projectId, 3, Math.floor(Math.random() * 1e6), saved.model));
                  if (!res) return;
                  setOptions(res.alternatives);
                  setDesignNote(res.alternatives.length ? (res.note ?? "") : (res.questions[0] ?? res.conflicts[0] ?? "No design was possible."));
                }} onChoose={useOption} />
            )}
            {hasHouse && <HeightsCard model={model} busy={busy} t={t} onOps={(ops) => void runOps(ops, true)} />}
            {hasHouse && <ServicesCard key={(model.plot.services ?? []).map((s) => s.kind).sort().join()} model={model} derived={derived} busy={busy} t={t} onPlace={async (kinds) => {
              const r = await guard(() => api.services(projectId, kinds, data.revision));
              if (r) { setData(r); r.notes.forEach((n) => flash(n, true)); }
            }} />}
          </StepCard>
          <StepCard n={3} open={open === 3} onToggle={() => setOpen(open === 3 ? 0 : 3)} t={t} title="step3" done={false}>
            <p className="small muted" style={{ margin: 0 }}>{t("step3Help")}</p>
            {hasHouse && <ChecksCard analysis={data.analysis} busy={busy} onOps={(ops) => runOps(ops, true)} />}
            {hasHouse && <RoomSizesCard derived={derived} units={model.project.display_units} />}
            {hasHouse && <VastuCard derived={derived} northDeg={model.plot.north_angle_deg} />}
            {hasHouse && <EasyHistory projectId={projectId} revision={data.revision} busy={busy} onRestore={async (vid) => {
              const r = await guard(() => api.restoreVersion(projectId, vid));
              if (r) { setData(r); setFit((n) => n + 1); flash("Gone back to that version. Undo brings the newer plan back."); }
            }} />}
            <div style={{ height: 460, border: "1px solid var(--line)", borderRadius: 10, overflow: "hidden" }}>
              <AssistantPanel projectId={projectId} busy={busy} suggestions={SUGGESTIONS[lang]} onHistory={history} intro={t("assistantIntro")}
                onApplyOps={(ops) => runOps(ops, true)} onUseAlternative={useOption}
                onRequirements={async (upd, plot) => {
                  const m = structuredClone(model);
                  if (upd) Object.assign(m.requirements, upd);
                  if (plot) m.plot = plot;
                  await saveModel(m);
                  setFit((n) => n + 1);
                }} />
            </div>
          </StepCard>
          <StepCard n={4} open={open === 4} onToggle={() => setOpen(open === 4 ? 0 : 4)} t={t} title="step4" done={data.artifacts.some((a) => a.revision === data.revision)}>
            <PanchayatReady model={model} analysis={data.analysis} busy={busy} t={t} onFix={fix} onDownload={() => void download("pdf")}>
              <label className="field small">{t("paperSize")}
                <select className="input" value={paper} aria-label={t("paperSize")}
                  onChange={(e) => { const v = e.target.value as Paper; setPaperState(v); setPaper(v); }}>
                  {PAPERS.map(([v, label]) => <option key={v} value={v}>{v === "A3" ? t("paperA3") : v === "A4" ? t("paperA4") : label}</option>)}
                </select></label>
            </PanchayatReady>
            <div className="notice small">{t("engineerCheck")}</div>
            <TitleDetails model={model} pack={pack} busy={busy} t={t} onSave={async (m) => { await saveModel(m); }} />
            <ApprovedDrawing projectId={projectId} revision={data.revision} busy={busy} />
            {hasHouse && <EstimateCard projectId={projectId} revision={data.revision} model={model} busy={busy} onSave={saveModel} flash={flash} />}
            {hasHouse && <PermitCard projectId={projectId} revision={data.revision} model={model} busy={busy} onSave={saveModel} flash={flash} />}
            {hasHouse && <CostCard projectId={projectId} revision={data.revision} model={model} busy={busy} onSave={saveModel} flash={flash} />}
            <details className="card flat col more-files" data-testid="more-files">
              <summary><strong>{t("moreFiles")}</strong></summary>
              {([["dxf", "dxf", "dxfHelp"], ["predcr", "predcr", "predcrHelp"], ["svg", "svgDl", "svgHelp"], ["package", "pkg", "pkgHelp"], ["ifc", "ifc", "ifcHelp"], ["csv", "csv", "csvHelp"]] as const).map(([kind, key, help]) => (
                <div key={kind} className="more-file">
                  <button className="btn" disabled={busy || !hasHouse} onClick={() => void download(kind)}>{t(key)}</button>
                  <span className="tiny muted">{t(help)}</span>
                </div>
              ))}
              <label className="field small">{t("cadVersion")}
                <select className="input" value={cad} onChange={(e) => { const v = e.target.value as CadVersion; setCad(v); setCadVersion(v); }}>
                  {CAD_VERSIONS.map(([v, label]) => <option key={v} value={v}>{label}</option>)}
                </select></label>
              <p className="tiny muted" style={{ margin: 0 }}>{t("dwgHow")}</p>
            </details>
            <button className="btn easy-big" disabled={busy || !hasHouse} onClick={() => { window.location.hash = `#/pictures/${projectId}`; }}>{t("picOpen")}</button>
            <button className="btn easy-big" disabled={busy || !hasHouse} onClick={() => setBoard(true)}>{t("presentation")}</button>
            {hasHouse && <ShareCard projectId={projectId} name={model.project.name} token={data.share_token ?? null} t={t} flash={flash}
              onChange={(tok) => setData({ ...data, share_token: tok })} />}
            <div className="card flat col" id="rule-toggle" style={{ gap: 6 }}>
              <div className="row" style={{ gap: 10 }}>
                <strong className="grow">{t("ruleChecks")}</strong>
                <div className="seg" role="group" aria-label={t("ruleChecks")}>
                  {([true, false] as const).map((v) => (
                    <button key={String(v)} aria-pressed={(model.project.rule_checks ?? true) === v} disabled={busy}
                      onClick={() => { const m = structuredClone(model); m.project.rule_checks = v; void saveModel(m); }}>{t(v ? "on" : "off")}</button>
                  ))}
                </div>
              </div>
              <p className="tiny muted" style={{ margin: 0 }}>{t("ruleChecksHelp")}</p>
            </div>
            {data.analysis.jurisdiction?.route && (() => {
              const r = data.analysis.jurisdiction.route;
              return (
                <details className="card flat col" style={{ gap: 6 }} data-testid="ksmart-route">
                  <summary><strong>{t("ksmartRoute")}</strong>: {r.label}</summary>
                  <div className="small">{r.form} · {r.timeline}</div>
                  <div className="tiny muted">{r.why}</div>
                  {!r.local_body_known && <div className="notice small">Choose the Panchayat / Municipality above: the documents depend on it.</div>}
                  <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>{r.checklist.map((c) => <li key={c}>{c}</li>)}</ul>
                  <div className="tiny muted">After the permit: {r.after_permit.join(" · ")}</div>
                  <div className="tiny muted">Source: {r.source}</div>
                </details>
              );
            })()}
          </StepCard>
          <StepCard n={5} open={open === 5} onToggle={() => setOpen(open === 5 ? 0 : 5)} t={t} title="schemesTitle" done={false}>
            <p className="small muted" style={{ margin: 0 }}>{t("schemesHelp")}</p>
            <div className="scheme-grid">
              {SCHEMES.map((s, i) => (
                <button key={s.key} className="scheme-card" aria-pressed={scheme === i}
                  onClick={() => { setScheme(i); storeScheme(i); if (hasHouse) setView("3d"); }}>
                  <svg viewBox="0 0 96 56" aria-hidden>
                    <rect width="96" height="56" fill="#f3f0ea" />
                    <rect y="46" width="96" height="10" fill={s.look.floor} />
                    <rect x="22" y="24" width="52" height="22" fill={s.look.wall} stroke="rgba(31,29,27,.18)" />
                    {s.look.cladding && <rect x="22" y="24" width="14" height="22" fill="#9a8d7c" />}
                    <path d="M16 25L48 8l32 17z" fill={s.look.roof} />
                    <rect x="44" y="32" width="9" height="14" fill="#3a3632" />
                  </svg>
                  <span className="scheme-name">{t(s.key)}</span>
                  <span className="scheme-sw tiny" aria-hidden>
                    {([["swWall", s.look.wall], ["swRoof", s.look.roof], ["swFloor", s.look.floor]] as const).map(([k, c]) => <span key={k}><i style={{ background: c }} />{t(k)}</span>)}
                  </span>
                </button>
              ))}
            </div>
          </StepCard>
        </aside>
        <main className="center easy-view">
          <div className="easy-view-switch seg" role="group" aria-label="View">
            <button aria-pressed={view === "2d"} onClick={() => setView("2d")}>{t("view2d")}</button>
            <button aria-pressed={view === "3d"} onClick={() => setView("3d")}>{t("view3d")}</button>
            {source && <button aria-pressed={view === "source"} onClick={() => setView("source")}>{t("yourDrawing")}</button>}
          </div>
          {view === "source" && source && <SourceView projectId={projectId} source={source} busy={busy} onRestored={(p) => { setData(p); setView("2d"); setFit((n) => n + 1); }} />}
          {view === "2d" && (hasHouse || model.building.floors.length > 1) && (
            <div className="canvas-tools" role="group" aria-label={t("view2d")}>  {/* one panel for what the plan shows */}
              {model.building.floors.length > 1 && (
                <div className="easy-floor-switch seg" role="group" aria-label="Floor">
                  {model.building.floors.map((f, i) => <button key={f.id} aria-pressed={fi === i} onClick={() => { setFloorIdx(i); setSelection(null); }}>{f.name}</button>)}
                </div>
              )}
              {hasHouse && <button className="btn furn-toggle" aria-pressed={furnOn} onClick={toggleFurn}>{furnOn ? t("hideFurniture") : t("showFurniture")}</button>}
              {hasHouse && <button className="btn furn-toggle mep-toggle" aria-pressed={mepOn} onClick={() => setMepOn((v) => !v)}>{mepOn ? t("hideMep") : t("showMep")}</button>}
            </div>
          )}
          {view === "source" ? null : !hasPlot && !hasHouse ? <div className="center-screen" style={{ minHeight: "100%" }}><p className="muted">{t("noPlanYet")}</p></div> :
            view === "2d" || !hasHouse ? (
              <CadCanvas floor={derived.floors[fi]} modelFloor={model.building.floors[fi]} plot={derived.plot.boundary} setbackRect={null}
                layers={{ ...DEFAULT_LAYERS, furniture: furnOn && !mepOn, mep: mepOn }} units={model.project.display_units} tool="select" snapOn selection={selection} errorIds={new Set()}
                busy={busy} onSelect={setSelection} onOps={(ops) => void runOps(ops, true)} onTool={() => undefined} fitSignal={fit}
                site={derived.site} hideTools />
            ) : <House3D model={model} derived={derived} look={SCHEMES[scheme].look} />}
          {view === "2d" && selection?.kind === "tree" && (() => {
            const tr = derived.site.trees?.find((x) => x.id === selection.id);
            if (!tr) return null;
            return (
              <div className="room-panel card col" role="dialog" aria-label={t("tree")}>
                <div className="row"><strong className="grow">{t(`tree_${tr.kind}` as Key)}</strong>
                  <button className="btn ghost sm" onClick={() => setSelection(null)} aria-label="Close">✕</button></div>
                <p className="small muted" style={{ margin: 0 }}>{t("treeHelp")}</p>
                <div className="row" style={{ gap: 8 }}>
                  <button className="btn easy-big grow" disabled={busy} onClick={() => void runOps([{ op: "move_tree", tree_id: tr.id, rotate_deg: 45 }], true)}>{t("turnTree")}</button>
                  <button className="btn easy-big grow" disabled={busy} onClick={async () => { if (await runOps([{ op: "delete_tree", tree_id: tr.id }], true)) setSelection(null); }}>{t("removeTree")}</button>
                </div>
              </div>
            );
          })()}
          {view === "2d" && selection?.kind === "furniture" && (() => {
            const f = derived.floors[fi].furniture?.find((x) => x.id === selection.id);
            if (!f) return null;
            const floor_id = model.building.floors[fi].id;
            return (
              <div className="room-panel card col" role="dialog" aria-label={t(`furn_${f.kind}` as Key)}>
                <div className="row"><strong className="grow">{t(`furn_${f.kind}` as Key)}</strong>
                  <button className="btn ghost sm" onClick={() => setSelection(null)} aria-label="Close">✕</button></div>
                <p className="small muted" style={{ margin: 0 }}>{t("furnitureHelp")}</p>
                <div className="row" style={{ gap: 8 }}>
                  <button className="btn easy-big grow" disabled={busy} onClick={() => void runOps([{ op: "move_furniture", furniture_id: f.id, rotate_deg: 90, floor_id }], true)}>↻ {t("turnTree")}</button>
                  <button className="btn easy-big grow" disabled={busy} onClick={async () => { if (await runOps([{ op: "delete_entity", entity_id: f.id, floor_id }], true)) setSelection(null); }}>{t("removeFurniture")}</button>
                </div>
              </div>
            );
          })()}
          {view === "2d" && selection?.kind === "service" && (() => {
            const sv = derived.site.services?.items.find((x) => x.id === selection.id);
            if (!sv) return null;
            return (
              <div className="room-panel card col" role="dialog" aria-label={sv.label}>
                <div className="row"><strong className="grow">{sv.label}</strong>
                  <button className="btn ghost sm" onClick={() => setSelection(null)} aria-label="Close">✕</button></div>
                <p className="small muted" style={{ margin: 0 }}>{t("serviceHelp")}</p>
                <button className="btn easy-big" disabled={busy} onClick={async () => { if (await runOps([{ op: "delete_service", service_id: sv.id }], true)) setSelection(null); }}>{t("removeService")}</button>
              </div>
            );
          })()}
          {view === "2d" && selRoom && (
            <RoomPanel room={selRoom} rooms={derived.floors[fi].rooms} placed={derived.floors[fi].furniture ?? []} units={model.project.display_units} busy={busy} t={t}
              onClose={() => setSelection(null)}
              onOps={async (ops) => { await runOps(ops.map((o) => ({ ...o, floor_id: model.building.floors[fi].id })), true); }}
              onDeleted={() => setSelection(null)} />
          )}
          {view === "2d" && hasHouse && !selRoom && <div className="easy-hint small">{t("tapRoom")}</div>}
          {view === "2d" && hasHouse && mepOn && !selRoom && (() => {
            const { points } = mepLayout(derived.floors[fi], derived.site.services?.items, fi === 0);
            return (
              <div className="card mep-legend small" data-testid="mep-legend">
                <strong>{t("mepTitle")}</strong>
                <table><tbody>{mepCounts(points).map(([k, n]) => <tr key={k}><td><b>{k}</b></td><td>{MEP_NAMES[k][lang]}</td><td className="mono">{n}</td></tr>)}</tbody></table>
                <p className="tiny muted">{t("mepNote")}</p>
              </div>
            );
          })()}
          {hasHouse && view === "2d" && !selRoom && !others && <button className="btn other-plans" disabled={busy} onClick={() => void showOthers()}>{t("otherPlans")}</button>}
          {others && (
            <div className="others" role="dialog" aria-label={t("otherPlans")}>
              <div className="row" style={{ gap: 10, flexWrap: "wrap" }}>
                <strong className="others-title">{t("otherPlansTitle")}</strong>
                <span className="spacer" />
                <button className="btn" disabled={busy} onClick={() => void showOthers()}>{t("threeMore")}</button>
                <button className="btn primary" onClick={() => setOthers(null)}>{t("keepMine")}</button>
              </div>
              {others.length === 0 ? <div className="center-screen"><div className="thinking"><i /><i /><i /></div></div> : (
                <div className="others-grid">
                  {others.map((a, i) => (
                    <div key={a.label + i} className="others-card">
                      <PlanThumbnail floor={a.derived.floors[0]} plot={a.derived.plot.boundary} width={420} height={300} />
                      <div className="row"><strong>{a.label}</strong><span className="spacer" />
                        <span className="small">{formatArea(a.derived.totals.builtup, model.project.display_units)}</span></div>
                      <div className="tiny muted">{a.derived.floors.flatMap((f) => f.rooms).filter((r) => r.type === "bedroom").length} {t("bedrooms").toLowerCase()} · {a.derived.floors.length} {t("floors").toLowerCase()}</div>
                      <button className="btn primary easy-big" disabled={busy} onClick={() => void useOption(a)}>{t("useThisPlan")}</button>
                    </div>
                  ))}
                </div>
              )}
              <p className="small muted" style={{ margin: 0 }}>{t("otherPlansNote")}</p>
            </div>
          )}
          {hasHouse && (
            <div className="easy-summary small">
              {formatArea(derived.totals.builtup, model.project.display_units)} · {model.requirements.bedrooms} {t("bedrooms")}
            </div>
          )}
        </main>
      </div>
      {toast && <div className={"toast" + (toast.err ? " err" : "")} role="status">{toast.text}</div>}
    </div>
  );
}

/** A read-only link to this plan for a client (no sign-in; the server leaves out names, addresses and parcel numbers). */
function ShareCard({ projectId, name, token, t, flash, onChange }: {
  projectId: string; name: string; token: string | null; t: (k: Key) => string; flash: (text: string, err?: boolean) => void; onChange: (token: string | null) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const url = token ? `${window.location.origin}${window.location.pathname}#/s/${token}` : "";
  const [comments, setComments] = useState<Awaited<ReturnType<typeof api.comments>>>([]);
  useEffect(() => { if (token) api.comments(projectId).then(setComments).catch(() => undefined); }, [projectId, token]);
  const act = async (fn: () => Promise<void>) => { setBusy(true); try { await fn(); } catch (e) { flash((e as Error).message, true); } finally { setBusy(false); } };
  return (
    <div className="card flat col share-card" data-testid="share-card" style={{ gap: 8 }}>
      <strong>{t("shareTitle")}</strong>
      <p className="tiny muted" style={{ margin: 0 }}>{t("shareHelp")}</p>
      {!token ? <button className="btn" disabled={busy} onClick={() => void act(async () => onChange((await api.share(projectId)).token))}>{t("shareMake")}</button> : <>
        <input className="input" readOnly value={url} aria-label={t("shareLink")} onFocus={(e) => e.target.select()} />
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <button className="btn" onClick={async () => {
            try { await navigator.clipboard.writeText(url); setCopied(true); window.setTimeout(() => setCopied(false), 2500); } catch { /* the link stays selectable in the field */ }
          }}>{copied ? t("copied") : t("copyLink")}</button>
          <a className="btn" href={`https://wa.me/?text=${encodeURIComponent(`${name}: ${url}`)}`} target="_blank" rel="noopener noreferrer">{t("shareWhatsApp")}</a>
          <button className="btn ghost" disabled={busy} onClick={() => void act(async () => { await api.unshare(projectId); onChange(null); })}>{t("shareStop")}</button>
        </div>
        <strong className="small">{t("commentsTitle")}{comments.length ? ` (${comments.length})` : ""}</strong>
        {!comments.length ? <p className="tiny muted" style={{ margin: 0 }}>{t("commentsNone")}</p> : (
          <ul className="share-comments" data-testid="share-comments">
            {comments.map((c) => (
              <li key={c.id}>
                <div className="row" style={{ gap: 6 }}>
                  <strong className="small grow">{c.author || t("commentsAnon")}</strong>
                  <span className="tiny muted">{new Date(c.created_at).toLocaleDateString()}</span>
                  <button className="btn ghost sm" aria-label={t("commentsDelete")} title={t("commentsDelete")}
                    onClick={() => void act(async () => { await api.deleteComment(projectId, c.id); setComments((l) => l.filter((x) => x.id !== c.id)); })}>✕</button>
                </div>
                <p className="small" style={{ margin: 0, whiteSpace: "pre-wrap" }}>{c.text}</p>
              </li>
            ))}
          </ul>
        )}
      </>}
    </div>
  );
}

function StepCard({ open, onToggle, title, done, t, children }: {
  n: number; open: boolean; onToggle: () => void; title: Key; done: boolean; t: (k: Key) => string; children: React.ReactNode;
}) {
  return (
    <section className={"card col easy-step" + (open ? " is-open" : "")} style={{ gap: 10 }}>
      <button className="row easy-step-head" onClick={onToggle} aria-expanded={open}>
        <h2 className="grow" style={{ textAlign: "left" }}>{t(title)}</h2>
        {done && <span className="chip ok">✓ {t("done")}</span>}
        <span aria-hidden>{open ? "▾" : "▸"}</span>
      </button>
      {open && children}
    </section>
  );
}

function PlotStep({ model, pack, busy, t, vision, projectId, revision, onSave, onPayload, onApplied, flash }: {
  model: Model; pack?: Pack; busy: boolean; t: (k: Key) => string; vision: boolean; projectId: string; revision: number;
  onSave: (m: Model) => Promise<void>; onPayload: (p: ProjectPayload) => void; onApplied: (p: ProjectPayload, rooms: boolean) => void;
  flash: (t: string, err?: boolean) => void;
}) {
  const [lang] = useLang();
  const [mode, setMode] = useState<"type" | "scan" | "upload">("type");
  const b = model.plot.boundary;
  const xs = b.map((p) => p.x), ys = b.map((p) => p.y);
  const road = model.plot.road_side ?? "S";
  const sx = b.length ? Math.max(...xs) - Math.min(...xs) : 0, sy = b.length ? Math.max(...ys) - Math.min(...ys) : 0;
  // people usually measure house plots in feet; metres is one tap away
  const [unit, setUnit] = useState<"ft" | "m">(b.length && model.project.display_units === "m" ? "m" : "ft");
  const k = unit === "ft" ? FT : 1000;
  const along = road === "S" || road === "N" ? sx : sy, away = road === "S" || road === "N" ? sy : sx;
  const [w, setW] = useState(along ? (along / k).toFixed(1) : "");
  const [l, setL] = useState(away ? (away / k).toFixed(1) : "");
  const [side, setSide] = useState<Side>(road);
  const [roadW, setRoadW] = useState(model.plot.road_width_m ? String(model.plot.road_width_m) : "");
  const [backLv, setBackLv] = useState(model.plot.back_level_mm ? String(+(model.plot.back_level_mm / (b.length && model.project.display_units === "m" ? 1000 : FT)).toFixed(2)) : "");
  const [lbt, setLbt] = useState(model.plot.local_body_type);
  const [district, setDistrict] = useState(model.plot.district);
  const [common, setCommon] = useState(model.plot.setbacks.front == null);
  const [reading, setReading] = useState<DrawingReading | null>(null);
  const [sourceId, setSourceId] = useState<string | null>(null);
  const [working, setWorking] = useState(false);
  const [lastPicture, setLastPicture] = useState<File | null>(null);  // the photo last read, for "trace it myself instead"
  const [tracing, setTracing] = useState<File | null>(null);
  const [shape, setShape] = useState<"rect" | "measured">(b.length > 4 ? "measured" : "rect");
  const [diag, setDiag] = useState("");

  const site = (m: Model) => {
    m.plot.road_width_m = num(roadW);
    const lv = num(backLv);
    m.plot.back_level_mm = lv ? Math.round(lv * k) : null;
    m.plot.roads = [];
    m.plot.local_body_type = lbt;
    m.plot.district = district;
    m.project.display_units = unit === "ft" ? "ft-in" : "m";
    if (common) m.plot.setbacks = { ...m.plot.setbacks, ...COMMON_SETBACKS, verified: false, source: "Common values chosen in Easy mode - confirm with the local body." };
  };
  const useShape = (r: ShapeResult) => {
    const m = structuredClone(model);
    m.plot.boundary = r.points;
    m.plot.road_side = "S";  // side A-B runs along the road and is drawn at the bottom
    m.plot.boundary_source = "site_measured";
    site(m);
    void onSave(m);
  };
  const save = async () => {
    const wm = num(w), lm = num(l);
    if (!wm || !lm) { flash("Enter both sizes.", true); return; }
    if (num(diag)) {
      const chk = await api.rectangleCheck(wm * k, lm * k, num(diag)! * k).catch(() => null);
      if (chk && !chk.rectangle) { flash(chk.message, true); return; }
    }
    const m = structuredClone(model);
    const W = wm * k, L = lm * k;
    const [X, Y] = side === "S" || side === "N" ? [W, L] : [L, W];
    m.plot.boundary = [{ x: 0, y: 0 }, { x: X, y: 0 }, { x: X, y: Y }, { x: 0, y: Y }];
    m.plot.road_side = side;
    site(m);
    void onSave(m);
  };

  const upload = async (file: File) => {
    const name = file.name.toLowerCase();
    setWorking(true);
    try {
      const b64 = await fileToBase64(file);
      if (name.endsWith(".dxf")) {
        const imp = await api.importReference(projectId, file.name, b64);
        const ref = imp.model.references[imp.model.references.length - 1];
        if (model.building.floors[0].rooms.length && !window.confirm("Replace the rooms of this plan with the rooms read from the DXF? (Undo is available.)")) {
          onPayload(imp);
          flash("DXF kept as a tracing layer in Advanced mode → Site.");
          return;
        }
        const res = await api.referenceRooms(projectId, ref.id, imp.revision, true);
        if (res.applied) {
          onApplied(res as ProjectPayload, true);
          flash(`${res.report.rooms.length} rooms read from the drawing (no AI). ${res.report.notes[0]} Check each room against the original.`);
        } else {
          onPayload(imp);
          flash(`No rooms could be found in this DXF (${res.report.notes.join(" ")}). It is kept as a tracing layer in Advanced mode → Site.`, true);
        }
        return;
      }
      if (file.type.startsWith("image/")) setLastPicture(file);
      const r = await api.readDrawing(projectId, file.name, b64);
      setReading(r.reading);
      setSourceId(r.source_id);
    } catch (e) { flash((e as Error).message, true); } finally { setWorking(false); }
  };

  // trace a picture yourself: the picture is kept with the plan, the tracing is checked like a reading, nothing is built yet
  const startTrace = async (file: File, keep: boolean) => {
    if (!file.type.startsWith("image/")) { flash("To trace a drawing, choose a photo or picture (JPG, PNG or WEBP).", true); return; }
    if (keep) {
      try { setSourceId((await api.keepSource(projectId, file.name, await fileToBase64(file))).source_id); } catch (e) { flash((e as Error).message, true); return; }
    }
    setReading(null);
    setTracing(file);
  };
  const traced = async (r: DrawingReading) => {
    try {
      setReading(await api.reviewReading(r, true));
      setTracing(null);
      flash("Check the rooms and sizes below, then build the plan.");
    } catch (e) { flash((e as Error).message, true); }
  };

  const apply = async (rooms: boolean, openings = true) => {
    if (!reading) return;
    try {
      const r = await api.applyReading(projectId, reading, rooms, revision, openings, sourceId);
      r.notes.slice(0, 2).forEach((n) => flash(n));
      setReading(null);
      onApplied(r, rooms);
    } catch (e) { flash((e as Error).message, true); }
  };

  const sideBtn = (s: Side, key: Key) => <button key={s} className="btn" aria-pressed={side === s} onClick={() => setSide(s)}>{t(key)}</button>;
  return (
    <div className="col">
      <p className="small muted" style={{ margin: 0 }}>{t("step1Help")}</p>
      <div className="seg input-mode" role="group" aria-label={t("step1")}>
        <button aria-pressed={mode === "type"} onClick={() => setMode("type")}>{t("typeSizes")}</button>
        <button aria-pressed={mode === "scan"} onClick={() => setMode("scan")}>{t("scanSketch")}</button>
        <button aria-pressed={mode === "upload"} onClick={() => setMode("upload")}>{t("uploadPlan")}</button>
      </div>
      {mode === "type" && (
        <div className="col">
          <div className="seg" role="group" aria-label="Units">
            <button aria-pressed={unit === "ft"} onClick={() => setUnit("ft")}>{t("feet")}</button>
            <button aria-pressed={unit === "m"} onClick={() => setUnit("m")}>{t("metres")}</button>
          </div>
          <div className="seg" role="group" aria-label="Plot shape">
            <button aria-pressed={shape === "rect"} onClick={() => setShape("rect")}>{t("shapeRect")}</button>
            <button aria-pressed={shape === "measured"} onClick={() => setShape("measured")}>{t("shapeMeasured")}</button>
          </div>
          <p className="tiny muted" style={{ margin: 0 }}>{t("shapeHelp")}</p>
          {shape === "measured" && (<>
            <div className="row">
              <label className="field grow">{t("roadWidth")} (m)<input className="input easy-input" inputMode="decimal" value={roadW} onChange={(e) => setRoadW(e.target.value)} placeholder="4" /></label>
              <label className="field grow">{t("backLevel")} ({t(unit === "ft" ? "feet" : "metres")})<input className="input easy-input" inputMode="decimal" value={backLv} onChange={(e) => setBackLv(e.target.value)} placeholder="0" /></label>
            </div>
            <p className="tiny muted" style={{ margin: 0 }}>{t("backLevelHelp")}</p>
            <MeasuredPlot unitMm={k} unitLabel={unit === "ft" ? "ft" : "m"} t={t} onUse={useShape} />
          </>)}
          {shape === "rect" && (<>
          <div className="row">
            <label className="field grow">{t("plotWidth")} ({t(unit === "ft" ? "feet" : "metres")})<input className="input easy-input" inputMode="decimal" value={w} onChange={(e) => setW(e.target.value)} placeholder={unit === "ft" ? "40" : "12"} /></label>
            <label className="field grow">{t("plotLength")} ({t(unit === "ft" ? "feet" : "metres")})<input className="input easy-input" inputMode="decimal" value={l} onChange={(e) => setL(e.target.value)} placeholder={unit === "ft" ? "60" : "18"} /></label>
          </div>
          <div className="field">{t("roadSide")}</div>
          <div className="easy-compass">
            <span />{sideBtn("N", "top")}<span />
            {sideBtn("W", "left")}<div className="easy-plot-icon" aria-hidden>▢</div>{sideBtn("E", "right")}
            <span />{sideBtn("S", "bottom")}<span />
          </div>
          <div className="row">
            <label className="field grow">{t("roadWidth")} (m)<input className="input easy-input" inputMode="decimal" value={roadW} onChange={(e) => setRoadW(e.target.value)} placeholder="4" /></label>
            <label className="field grow">{t("localBody")}
              <select className="input easy-input" value={lbt} onChange={(e) => setLbt(e.target.value)}>
                <option value="unknown">—</option>{pack?.local_bodies.map((x) => <option key={x.id} value={x.id}>{place(x.label, lang)}</option>)}
              </select></label>
          </div>
          <label className="field">{t("backLevel")} ({t(unit === "ft" ? "feet" : "metres")})<input className="input easy-input" inputMode="decimal" value={backLv} onChange={(e) => setBackLv(e.target.value)} placeholder="0" /></label>
          <p className="tiny muted" style={{ margin: 0 }}>{t("backLevelHelp")}</p>
          <details className="small step1-more">
            <summary>{t("moreOptional")}</summary>
            {pack && pack.districts.length > 0 && (
              <label className="field">{t("district")}
                <select className="input easy-input" value={district} onChange={(e) => setDistrict(e.target.value)}>
                  <option value="">—</option>{pack.districts.map((d) => <option key={d} value={d}>{place(d, lang)}</option>)}</select></label>
            )}
            <label className="field">{t("rectDiag")} ({t(unit === "ft" ? "feet" : "metres")})
              <input className="input easy-input" inputMode="decimal" value={diag} onChange={(e) => setDiag(e.target.value)} /></label>
            <label className="check small"><input type="checkbox" checked={common} onChange={(e) => setCommon(e.target.checked)} />{t("commonSetbacks")}</label>
          </details>
          <button className="btn primary easy-big" disabled={busy} onClick={() => void save()}>{t("savePlot")}</button>
          </>)}
        </div>
      )}
      {(mode === "scan" || mode === "upload") && (
        <div className="col">
          {!vision && <div className="notice small">{t("aiNeeded")}</div>}
          <p className="small muted" style={{ margin: 0 }}>{mode === "upload" ? t("uploadHelp") : t("takePhoto")}</p>
          <input type="file" aria-label={mode === "scan" ? t("scanSketch") : t("uploadPlan")} disabled={working || busy}
            accept={mode === "scan" ? "image/*" : "image/*,.pdf,.dxf,.dwg,.dwf"} {...(mode === "scan" ? { capture: "environment" } : {})}
            onChange={(e) => { const f = e.target.files?.[0]; if (f) void upload(f); e.target.value = ""; }} />
          <div className={"card flat col trace-offer" + (vision ? "" : " main")}>
            <strong className="small">{vision ? "Or trace it yourself (no AI needed)" : "Trace your drawing yourself"}</strong>
            <span className="tiny muted">Draw a box over each room on your photo and type the sizes written in it. Most reliable for hand sketches.</span>
            <input type="file" accept="image/*" aria-label="Trace a picture yourself" disabled={working || busy}
              onChange={(e) => { const f = e.target.files?.[0]; if (f) void startTrace(f, true); e.target.value = ""; }} />
          </div>
          {working && <div className="thinking"><i /><i /><i /> {t("reading")}</div>}
          {reading && lastPicture && !reading.notes.some((n) => n.startsWith("Rooms traced by you")) && (
            <button className="btn" onClick={() => void startTrace(lastPicture, false)}>The reading is wrong? Trace it myself instead</button>
          )}
          {reading && <ReadingReview reading={reading} onChange={setReading} t={t} onApply={apply} />}
          {tracing && <TraceDrawing file={tracing} wallM={model.building.walls.interior_thickness / 1000} onDone={(r) => void traced(r)} onClose={() => setTracing(null)} />}
        </div>
      )}
    </div>
  );
}

function ReadingReview({ reading, onChange, t, onApply }: { reading: DrawingReading; onChange: (r: DrawingReading) => void; t: (k: Key) => string; onApply: (rooms: boolean, openings: boolean) => void }) {
  const [openings, setOpenings] = useState(true);
  const set = (fn: (r: DrawingReading) => void) => { const r = structuredClone(reading); fn(r); onChange(r); };
  const field = (label: string, v: number | null, fn: (r: DrawingReading, x: number | null) => void) => (
    <label className="field" key={label}>{label}<input className="input mono" inputMode="decimal" value={v ?? ""} onChange={(e) => set((r) => fn(r, num(e.target.value)))} /></label>
  );
  // a low-confidence reading of a blurred drawing can contain rooms that are not on it: never build a house from it
  const unsure = reading.confidence === "low";
  const placed = unsure ? 0 : reading.rooms.filter((r) => r.x_m != null && r.y_m != null && r.width_m && r.length_m).length;
  return (
    <div className="card flat col">
      <div className="notice small">{t("checkValues")} (confidence: {reading.confidence})</div>
      {unsure && reading.rooms.length > 0 && <div className="notice err small">{t("lowConfidence")}</div>}
      {!unsure && reading.rooms.length > 0 && placed === 0 && <div className="notice small">{t("noPositions")}</div>}
      <div className="form-grid">
        {field(t("rvPlotW"), reading.plot.width_m, (r, x) => { r.plot.width_m = x; })}
        {field(t("rvPlotL"), reading.plot.depth_m, (r, x) => { r.plot.depth_m = x; })}
        {field(t("rvAB"), reading.plot.side_ab_m, (r, x) => { r.plot.side_ab_m = x; })}
        {field(t("rvBC"), reading.plot.side_bc_m, (r, x) => { r.plot.side_bc_m = x; })}
        {field(t("rvCD"), reading.plot.side_cd_m, (r, x) => { r.plot.side_cd_m = x; })}
        {field(t("rvDA"), reading.plot.side_da_m, (r, x) => { r.plot.side_da_m = x; })}
        {field(t("rvDiag"), reading.plot.diagonal_ac_m, (r, x) => { r.plot.diagonal_ac_m = x; })}
        {field(t("rvRoadW"), reading.plot.road_width_m, (r, x) => { r.plot.road_width_m = x; })}
        {field(t("rvFront"), reading.setbacks.front_m, (r, x) => { r.setbacks.front_m = x; })}
        {field(t("rvRear"), reading.setbacks.rear_m, (r, x) => { r.setbacks.rear_m = x; })}
        {field(t("bedrooms"), reading.house.bedrooms, (r, x) => { r.house.bedrooms = x == null ? null : Math.round(x); })}
        {field(t("rvToilets"), reading.house.toilets, (r, x) => { r.house.toilets = x == null ? null : Math.round(x); })}
      </div>
      {reading.rooms.length > 0 && (
        <table className="data"><thead><tr><th>{t("rvRoom")}</th><th>W m</th><th>L m</th><th>{t("rvWritten")}</th></tr></thead><tbody>
          {reading.rooms.map((rm, i) => (
            <tr key={i}><td>{rm.name}</td>
              <td><input className="input mono" style={{ width: 64 }} value={rm.width_m ?? ""} onChange={(e) => set((r) => { r.rooms[i].width_m = num(e.target.value); })} /></td>
              <td><input className="input mono" style={{ width: 64 }} value={rm.length_m ?? ""} onChange={(e) => set((r) => { r.rooms[i].length_m = num(e.target.value); })} /></td>
              <td className="tiny muted">{rm.as_written}</td></tr>
          ))}
        </tbody></table>
      )}
      {reading.unreadable.length > 0 && <div className="small">{fmt(t("rvCouldNot"), { x: reading.unreadable.join("; ") })}</div>}
      <button className="btn primary" onClick={() => onApply(false, openings)}>{t("useValues")}</button>
      {placed > 0 && <label className="check small"><input type="checkbox" checked={openings} onChange={(e) => setOpenings(e.target.checked)} />{t("placeOpenings")}</label>}
      {placed > 0 && <button className="btn" onClick={() => onApply(true, openings)}>{t("buildFromPlan")} ({placed})</button>}
    </div>
  );
}

function HouseStep({ model, busy, t, options, units, onDesign, onChoose, note }: {
  model: Model; busy: boolean; t: (k: Key) => string; options: Alternative[]; units: Model["project"]["display_units"]; note: string;
  onDesign: (m: Model) => Promise<void>; onChoose: (a: Alternative) => void;
}) {
  const [r, setR] = useState(() => structuredClone(model.requirements));
  const [size, setSize] = useState(r.target_builtup_m2 ? String(Math.round(r.target_builtup_m2 * 10.7639)) : "");
  const [designing, setDesigning] = useState(false);
  const upd = (patch: Partial<typeof r>) => setR({ ...r, ...patch });
  return (
    <div className="col">
      <Stepper label={t("bedrooms")} value={r.bedrooms} min={1} max={6} onChange={(v) => upd({ bedrooms: v, attached_baths: Math.min(r.attached_baths, v) })} />
      <Stepper label={t("attached")} value={r.attached_baths} max={r.bedrooms} onChange={(v) => upd({ attached_baths: v })} />
      <Stepper label={t("common")} value={r.common_baths} max={3} onChange={(v) => upd({ common_baths: v })} />
      <Stepper label={t("floors")} value={r.floors} min={1} max={3} onChange={(v) => upd({ floors: v, staircase: v > 1 || r.staircase })} />
      <div className="row" style={{ flexWrap: "wrap", gap: 14 }}>
        {([["sitout", "sitout"], ["car_porch", "carPorch"], ["staircase", "staircase"], ["work_area", "workArea"], ["store", "storeRoom"]] as const).map(([k, key]) => (
          <label key={k} className="check"><input type="checkbox" checked={r[k]} onChange={(e) => upd({ [k]: e.target.checked })} />{t(key)}</label>
        ))}
        {/* extra rooms the generator places next to the common rooms */}
        {([["study", "Study", "studyRoom"], ["prayer", "Prayer room", "poojaRoom"], ["other", "Home theatre / gym", "extraRoom"]] as const).map(([type, name, key]) => {
          const on = r.room_requests.some((q) => q.type === type);
          return (
            <label key={type} className="check"><input type="checkbox" checked={on} onChange={(e) => upd({
              room_requests: e.target.checked
                ? [...r.room_requests, { id: `RQ${Math.random().toString(36).slice(2, 10)}`, type, name, clear_width: null, clear_depth: null, attached_bath: false }]
                : r.room_requests.filter((q) => q.type !== type),
            })} />{t(key)}</label>
          );
        })}
      </div>
      <label className="field">{t("sizeTarget")}<input className="input easy-input" inputMode="numeric" value={size} placeholder="1200" onChange={(e) => setSize(e.target.value)} /></label>
      <button className="btn primary easy-big" disabled={busy || designing} onClick={async () => {
        const m = structuredClone(model);
        m.requirements = { ...r, target_builtup_m2: num(size) ? num(size)! / 10.7639 : null };
        setDesigning(true);
        try { await onDesign(m); } finally { setDesigning(false); }
      }}>{designing ? t("designing") : t("design")}</button>
      {options.length === 0 && model.building.floors.some((f) => f.rooms.length) && <p className="tiny muted" style={{ margin: 0 }}>{t("tryAgain")}</p>}
      {note && !designing && (
        <div className="notice" role="alert">{options.length === 0 && <strong>{t("noFit")}</strong>}<div className="small" style={{ marginTop: 4 }}>{note}</div></div>
      )}
      {options.length > 0 && (
        <div className="alt-grid">
          {options.map((a) => (
            <div key={a.label} className="alt-card">
              <PlanThumbnail floor={a.derived.floors[0]} plot={a.derived.plot.boundary} width={320} height={170} />
              <div className="row"><strong>{a.label}</strong><span className="spacer" /><span className="mono small">{formatArea(a.derived.totals.builtup, units)}</span></div>
              {vastuShort(a.derived, a.model.plot.north_angle_deg) && <span className="tiny muted">{fmt(t("vastuShort"), { x: vastuShort(a.derived, a.model.plot.north_angle_deg) })}</span>}
              <button className="btn primary" onClick={() => onChoose(a)}>{t("choose")}</button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

const FINISHES: [string, Key][] = [["tile", "finishTile"], ["wet-tile", "finishWetTile"], ["wood", "finishWood"], ["granite", "finishGranite"],
  ["red-oxide", "finishRedOxide"], ["concrete", "finishConcrete"]];
const PAINTS: [string, Key][] = [["#f4f1ea", "paintWhite"], ["#e9dcc6", "paintSand"], ["#d8c3a5", "paintBeige"], ["#c9d6c3", "paintSage"],
  ["#cfd5d9", "paintMist"], ["#e4c9b8", "paintBlush"], ["#7f8f80", "paintOlive"], ["#3f4a52", "paintCharcoal"]];

function RoomPanel({ room, rooms, placed, units, busy, t, onOps, onClose, onDeleted }: {
  room: DerivedRoom; rooms: DerivedRoom[]; placed: PlacedItem[]; units: Model["project"]["display_units"]; busy: boolean; t: (k: Key) => string;
  onOps: (ops: Record<string, unknown>[]) => Promise<void>; onClose: () => void; onDeleted: () => void;
}) {
  const step = units === "ft-in" ? FT : 300;  // one foot, or 30 cm
  const [name, setName] = useState(room.name);
  useEffect(() => setName(room.name), [room.id, room.name]);
  const size = (dx: number, dy: number) => onOps([{ op: "set_room_size", room_id: room.id,
    clear_x: dx ? room.clear_width + dx * step : null, clear_y: dy ? room.clear_depth + dy * step : null }]);
  return (
    <div className="card room-panel col" role="dialog" aria-label={`Change ${room.name}`}>
      <div className="row"><strong className="grow">{room.name}</strong><button className="btn ghost sm" onClick={onClose}>{t("close")}</button></div>
      <div className="small muted">{formatLength(room.clear_width, units)} × {formatLength(room.clear_depth, units)} · {formatArea(room.clear_area, units)}</div>
      <div className="room-panel-grid">
        <button className="btn" disabled={busy} onClick={() => void size(1, 0)}>↔ {t("wider")}</button>
        <button className="btn" disabled={busy} onClick={() => void size(-1, 0)}>→← {t("narrower")}</button>
        <button className="btn" disabled={busy} onClick={() => void size(0, 1)}>↕ {t("longer")}</button>
        <button className="btn" disabled={busy} onClick={() => void size(0, -1)}>↓↑ {t("shorter")}</button>
      </div>
      <div className="row">
        <input className="input grow" value={name} aria-label={t("rename")} onChange={(e) => setName(e.target.value)} />
        <button className="btn" disabled={busy || !name.trim() || name === room.name}
          onClick={() => void onOps([{ op: "update_room", room_id: room.id, name: name.trim() }])}>{t("rename")}</button>
      </div>
      {!room.stair && (
        <select className="input" value="" aria-label={t("roundWall")} disabled={busy}
          onChange={(e) => { if (e.target.value) void onOps([{ op: "curve_wall", room_id: room.id, side: e.target.value }]); }}>
          <option value="">◠ {t("roundWall")}</option>
          <option value="N">{t("sideTop")}</option><option value="E">{t("sideRight")}</option>
          <option value="S">{t("sideBottom")}</option><option value="W">{t("sideLeft")}</option>
        </select>
      )}
      {!room.stair && (
        <button className="btn sm" disabled={busy} onClick={() => void onOps([{ op: "update_room", room_id: room.id, furniture_turn: (room.furniture_turn ?? 0) + 1 }])}>↻ {t("turnFurniture")}</button>
      )}
      {!room.stair && (
        <select className="input" value="" aria-label={t("addFurniture")} disabled={busy}
          onChange={(e) => {
            if (!e.target.value) return;
            // each new piece goes to the next free spot around the room's centre, so pieces don't stack
            const ring = room.clear_rings[0]?.[0] ?? [];
            const spots = [[0, 0], [0, -1200], [0, 1200], [-1200, 0], [1200, 0], [-1200, -1200], [1200, 1200], [1200, -1200], [-1200, 1200]]
              .map(([dx, dy]): XY => [room.label_pos[0] + dx, room.label_pos[1] + dy]).filter((p) => inRing(p, ring));
            const free = spots.find((p) => !placed.some((f) => Math.hypot(f.position[0] - p[0], f.position[1] - p[1]) < 600)) ?? room.label_pos;
            void onOps([{ op: "add_furniture", kind: e.target.value, x: free[0], y: free[1] }]);
          }}>
          <option value="">＋ {t("addFurniture")}</option>
          {Object.keys(FURNITURE).map((k) => <option key={k} value={k}>{t(`furn_${k}` as Key)}</option>)}
        </select>
      )}
      {!room.stair && (
        <div className="col room-interior" style={{ gap: 6 }}>
          <strong className="small">{t("interior")}</strong>
          <label className="field small">{t("floorFinish")}
            <select className="input" value={room.floor_finish ?? "auto"} disabled={busy}
              onChange={(e) => void onOps([{ op: "update_room", room_id: room.id, floor_finish: e.target.value }])}>
              <option value="auto">{t("finishAuto")}</option>
              {FINISHES.map(([v, k]) => <option key={v} value={v}>{t(k)}</option>)}
            </select></label>
          <span className="small">{t("wallPaint")}</span>
          <div className="paint-row" role="group" aria-label={t("wallPaint")}>
            <button className="paint-sw paint-auto" aria-pressed={!room.wall_colour} disabled={busy} title={t("finishAuto")} aria-label={t("finishAuto")}
              onClick={() => void onOps([{ op: "update_room", room_id: room.id, wall_colour: "auto" }])}>A</button>
            {PAINTS.map(([c, k]) => (
              <button key={c} className="paint-sw" style={{ background: c }} aria-pressed={room.wall_colour === c} disabled={busy} title={t(k)} aria-label={t(k)}
                onClick={() => void onOps([{ op: "update_room", room_id: room.id, wall_colour: c }])} />
            ))}
          </div>
        </div>
      )}
      {room.stair && (
        <label className="field small">{t("stairKind")}
          <select className="input" value={room.stair.kind ?? "u"} disabled={busy}
            onChange={(e) => void onOps([{ op: "update_room", room_id: room.id, stair_kind: e.target.value }])}>
            <option value="u">{t("stairU")}</option><option value="l">{t("stairL")}</option><option value="straight">{t("stairStraight")}</option>
          </select>
          {!room.stair.fits && <span className="tiny" style={{ color: "var(--red)" }}>{t("stairNoFit")}</span>}
        </label>
      )}
      <select className="input" value="" aria-label={t("swapWith")} disabled={busy}
        onChange={(e) => { if (e.target.value) void onOps([{ op: "swap_rooms", room_a: room.id, room_b: e.target.value }]); }}>
        <option value="">{t("swapWith")}</option>
        {rooms.filter((r) => r.id !== room.id).map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
      </select>
      <button className="btn ghost danger sm" disabled={busy} onClick={async () => {
        if (window.confirm(`${t("deleteRoom")}: ${room.name}?`)) { await onOps([{ op: "delete_room", room_id: room.id }]); onDeleted(); }
      }}>{t("deleteRoom")}</button>
    </div>
  );
}

/** Plinth, ceiling, slab and parapet heights: the section, elevation, 3D and drawings follow them. */
function HeightsCard({ model, busy, t, onOps }: { model: Model; busy: boolean; t: (k: Key) => string; onOps: (ops: Record<string, unknown>[]) => void }) {
  const b = model.building, units = model.project.display_units;
  const set = (k: string) => (mm: number | null) => { if (mm != null) onOps([{ op: "set_heights", [k]: Math.round(mm) }]); };
  return (
    <div className="card col" style={{ gap: 8 }} data-testid="heights-card">
      <strong>{t("heightsTitle")}</strong>
      <p className="small muted" style={{ margin: 0 }}>{t("heightsHelp")}</p>
      <LengthInput label={t("plinthHeight")} value={b.plinth_height} units={units} disabled={busy} onCommit={set("plinth")} />
      <LengthInput label={t("ceilingHeight")} value={b.walls.height} units={units} disabled={busy} onCommit={set("ceiling")} />
      <LengthInput label={t("slabThickness")} value={b.roof.slab_thickness ?? 150} units={units} disabled={busy} onCommit={set("slab")} />
      {b.roof.kind === "flat" && <LengthInput label={t("parapetHeight")} value={b.roof.parapet} units={units} disabled={busy} onCommit={set("parapet")} />}
    </div>
  );
}

function ServicesCard({ model, derived, busy, t, onPlace }: {
  model: Model; derived: Derived; busy: boolean; t: (k: Key) => string; onPlace: (kinds: ServiceKind[]) => Promise<void>;
}) {
  const have = new Set(model.plot.services?.map((s) => s.kind) ?? []);
  const [well, setWell] = useState(have.has("well"));
  const [septic, setSeptic] = useState(have.has("septic_tank"));
  const [waste, setWaste] = useState(have.has("waste_pit"));
  const [rain, setRain] = useState(have.has("rainwater_pit"));
  const [pool, setPool] = useState(have.has("swimming_pool"));
  const [trees, setTrees] = useState((model.plot.trees?.length ?? 0) > 0);
  const dist = derived.site.services?.distances ?? [];
  const ws = dist.filter((d) => d.from === "well");
  return (
    <div className="card flat col" style={{ gap: 8 }}>
      <strong>{t("outside")}</strong>
      <label className="check"><input type="checkbox" checked={well} onChange={(e) => setWell(e.target.checked)} />{t("well")}</label>
      <label className="check"><input type="checkbox" checked={septic} onChange={(e) => setSeptic(e.target.checked)} />{t("septic")}</label>
      <label className="check"><input type="checkbox" checked={waste} onChange={(e) => setWaste(e.target.checked)} />{t("wastePit")}</label>
      <label className="check"><input type="checkbox" checked={rain} onChange={(e) => setRain(e.target.checked)} />{t("rainPit")}</label>
      <label className="check"><input type="checkbox" checked={pool} onChange={(e) => setPool(e.target.checked)} />{t("pool")}</label>
      <label className="check"><input type="checkbox" checked={trees} onChange={(e) => setTrees(e.target.checked)} />{t("treesOption")}</label>
      <button className="btn" disabled={busy} onClick={() => void onPlace([
        ...(well ? ["well"] as const : []), ...(septic ? ["septic_tank", "soak_pit"] as const : []), ...(waste ? ["waste_pit"] as const : []), ...(rain ? ["rainwater_pit"] as const : []), ...(pool ? ["swimming_pool"] as const : []),
        ...(trees ? ["trees"] as const : [])])}>
        {t("placeServices")}</button>
      <p className="tiny muted" style={{ margin: 0 }}>{t("servicesHelp")}</p>
      {ws.length > 0 && (
        <div className={"notice small" + (Math.min(...ws.map((d) => d.m)) < 7.5 ? " err" : "")}>
          Well to septic tank / soak pit / waste pit: {Math.min(...ws.map((d) => d.m)).toFixed(1)} m (draft minimum 7.5 m, to be confirmed by the engineer)
        </div>
      )}
    </div>
  );
}

type LBList = Awaited<ReturnType<typeof api.localBodies>>;
const LB_KEY: Record<string, "grama_panchayat" | "municipality" | "corporation"> = { panchayat: "grama_panchayat", municipality: "municipality", corporation: "corporation" };

// construction specification printed on the sheet; the options are common Kerala practice, offered as suggestions only
const SPEC: [string, Key, string[]][] = [
  ["foundation", "specFoundation", ["RR masonry in CM 1:6", "RCC column footings as per structural design"]],
  ["plinth", "specPlinth", ["RR masonry in CM 1:6 with RCC plinth beam", "Solid block masonry with RCC plinth beam"]],
  ["walls", "specWalls", ["Laterite masonry in CM 1:6", "Solid concrete block masonry in CM 1:6", "Brick masonry in CM 1:6"]],
  ["roof", "specRoof", ["RCC slab 12 cm thick", "RCC sloped roof with clay tiles", "Steel truss with sheet roofing"]],
  ["flooring", "specFlooring", ["Vitrified tiles", "Ceramic tiles", "Granite"]],
  ["joinery", "specJoinery", ["Wooden frames, flush shutters", "Wooden frames, panelled shutters; UPVC windows"]],
];

function TitleDetails({ model, pack, busy, t, onSave }: { model: Model; pack?: Pack; busy: boolean; t: (k: Key) => string; onSave: (m: Model) => Promise<void> }) {
  const [lang] = useLang();
  const p = model.plot, pr = model.project;
  const [f, setF] = useState({ district: p.district, type: p.local_body_type, name: p.local_body_name, village: p.village, taluk: p.taluk,
    survey: p.survey_number, block: p.block_number, tp: p.thandaper_number, nb: p.nearest_building_no ?? "", post: p.electric_post_no ?? "", wind: p.wind_from ?? "", applicant: pr.applicant_name, address: pr.applicant_address });
  const [spec, setSpec] = useState<Record<string, string>>({ ...(pr.specification ?? {}) });
  const [list, setList] = useState<LBList | null>(null);
  useEffect(() => { api.localBodies(model.plot.jurisdiction).then(setList).catch(() => undefined); }, [model.plot.jurisdiction]);
  const set = (k: keyof typeof f, v: string) => setF({ ...f, [k]: v });
  const names = list && f.district && LB_KEY[f.type] ? list.districts[f.district]?.[LB_KEY[f.type]] ?? [] : [];
  const known = !f.name || names.includes(f.name);
  return (
    <details className="card flat col" id="title-details" style={{ gap: 8 }} open={!p.local_body_name || !pr.applicant_name}>
      <summary><strong>{t("titleDetails")}</strong></summary>
      <p className="tiny muted" style={{ margin: 0 }}>{t("titleHelp")}</p>
      <label className="field">{t("district")}
        <select className="input" value={f.district} onChange={(e) => setF({ ...f, district: e.target.value, name: "" })}>
          <option value="">—</option>{pack?.districts.map((d) => <option key={d} value={d}>{place(d, lang)}</option>)}</select></label>
      <label className="field">{t("lbType")}
        <select className="input" value={f.type} onChange={(e) => setF({ ...f, type: e.target.value, name: "" })}>
          <option value="unknown">—</option>{pack?.local_bodies.map((x) => <option key={x.id} value={x.id}>{place(x.label, lang)}</option>)}</select></label>
      <label className="field">{t("lbName")}
        {names.length > 0 ? (
          <select className="input" value={known ? f.name : "__other"} onChange={(e) => set("name", e.target.value === "__other" ? "" : e.target.value)}>
            <option value="">—</option>{names.map((n) => <option key={n}>{n}</option>)}
          </select>
        ) : <input className="input" value={f.name} placeholder={t("lbPick")} onChange={(e) => set("name", e.target.value)} />}
      </label>
      {list && <p className="tiny muted" style={{ margin: 0 }}>{names.length ? fmt(t("lbCount"), { n: names.length, d: place(f.district, lang) }) : ""}{lang === "ml" ? t("lbNoteMl") : list.note}</p>}
      <div className="form-grid">
        <label className="field">{t("village")}<input className="input" value={f.village} onChange={(e) => set("village", e.target.value)} /></label>
        <label className="field">{t("taluk")}<input className="input" value={f.taluk} onChange={(e) => set("taluk", e.target.value)} /></label>
        <label className="field">{t("surveyNo")}<input className="input" value={f.survey} onChange={(e) => set("survey", e.target.value)} /></label>
        <label className="field">{t("blockNo")}<input className="input" value={f.block} onChange={(e) => set("block", e.target.value)} /></label>
        <label className="field">{t("thandaper")}<input className="input" value={f.tp} onChange={(e) => set("tp", e.target.value)} /></label>
        <label className="field">{t("nearBuilding")}<input className="input" value={f.nb} onChange={(e) => set("nb", e.target.value)} /></label>
        <label className="field">{t("elecPost")}<input className="input" value={f.post} onChange={(e) => set("post", e.target.value)} /></label>
        <label className="field">{t("windFrom")}
          <select className="input" value={f.wind} onChange={(e) => set("wind", e.target.value)}>
            <option value="">—</option>{["N", "NE", "E", "SE", "S", "SW", "W", "NW"].map((d) => <option key={d} value={d}>{d}</option>)}</select></label>
        <label className="field">{t("applicant")}<input className="input" value={f.applicant} onChange={(e) => set("applicant", e.target.value)} /></label>
      </div>
      <p className="tiny muted" style={{ margin: 0 }}>{t("windHelp")}</p>
      <label className="field">{t("applicantAddress")}<textarea className="input" rows={3} value={f.address} onChange={(e) => set("address", e.target.value)} /></label>
      <fieldset className="plain col spec-fields" style={{ gap: 6 }}>
        <legend className="small"><strong>{t("specTitle")}</strong></legend>
        <p className="tiny muted" style={{ margin: 0 }}>{t("specHelp")}</p>
        {SPEC.map(([k, label, options]) => (
          <label key={k} className="field small">{t(label)}
            <input className="input" list={`spec-${k}`} value={spec[k] ?? ""} placeholder={t("specBlank")} onChange={(e) => setSpec({ ...spec, [k]: e.target.value })} />
            <datalist id={`spec-${k}`}>{options.map((o) => <option key={o} value={o} />)}</datalist>
          </label>
        ))}
      </fieldset>
      <p className="tiny muted" style={{ margin: 0 }}>{t("ksmartNote")}</p>
      <button className="btn primary" disabled={busy} onClick={() => {
        const m = structuredClone(model);
        m.project.specification = Object.fromEntries(Object.entries(spec).map(([k, v]) => [k, v.trim()]).filter(([, v]) => v));
        Object.assign(m.plot, { district: f.district, local_body_type: f.type, local_body_name: f.name, village: f.village, taluk: f.taluk,
          survey_number: f.survey, block_number: f.block, thandaper_number: f.tp,
          nearest_building_no: f.nb, electric_post_no: f.post, wind_from: f.wind as Model["plot"]["wind_from"] });
        Object.assign(m.project, { applicant_name: f.applicant, applicant_address: f.address });
        void onSave(m);
      }}>{t("saveDetails")}</button>
    </details>
  );
}

