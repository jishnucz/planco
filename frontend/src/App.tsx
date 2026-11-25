import { lazy, Suspense, useEffect, useState } from "react";
import { api, downloadArtifact, getPaper, getToken, PAPERS, setPaper, setToken, SIGNED_OUT, type Paper } from "./api";
import { AccountMenu, forgetMe } from "./components/AccountMenu";
import { Gallery } from "./components/Gallery";
import { AuthPage, Landing } from "./components/Landing";
import { LegalPage } from "./components/Legal";
import { ForgotPage, ResetPage } from "./components/AccountPages";
import { CompassClock, Toolbox } from "./components/Toolbox";
import { PlanThumb } from "./components/PlanThumb";
import { ProfilePage } from "./components/ProfilePage";
import { fmt, useLang } from "./i18n";
import type { Pack } from "./types";

// the screens with the 3D view load when they are opened, so the home page and sign-in load fast on a phone
const EasyWorkspace = lazy(() => import("./components/EasyWorkspace").then((m) => ({ default: m.EasyWorkspace })));
const Workspace = lazy(() => import("./components/Workspace").then((m) => ({ default: m.Workspace })));
const HousePictures = lazy(() => import("./components/HousePictures").then((m) => ({ default: m.HousePictures })));
const SharedPlan = lazy(() => import("./components/SharedPlan").then((m) => ({ default: m.SharedPlan })));

function AiCard() {
  const [, , t] = useLang();
  const [st, setSt] = useState<Awaited<ReturnType<typeof api.aiStatus>> | null>(null);
  const [test, setTest] = useState<string>("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.aiStatus().then(setSt).catch(() => undefined); }, []);
  if (!st) return null;
  return (
    <div className="card col home-ai" data-testid="ai-card">
      <div className="row"><strong className="grow">{t("aiService")}</strong>
        <span className={`chip ${st.configured ? "ok" : "warn"}`}>{st.configured ? `${st.provider}${st.model ? ` · ${st.model}` : ""}` : t("aiOffline")}</span></div>
      <div className="tiny muted">{fmt(t("aiUses"), { x: `${st.uses.join("; ")}. ${st.not_ai.join("; ")}` })}</div>
      {!st.configured && <div className="tiny">{t("aiOfflineHelp")} <a href="#/profile/ai">{t("aiAddKey")}</a></div>}
      <div className="row">
        <button className="btn sm" disabled={busy} onClick={async () => {
          setBusy(true); setTest("");
          try { const r = await api.aiTest(); setTest(r.ok ? fmt(t("aiWorking"), { x: `${r.provider}${r.latency_ms ? `, ${r.latency_ms} ms` : ""}` }) : fmt(t("aiNotWorking"), { x: r.message ?? r.provider })); }
          catch (e) { setTest((e as Error).message); } finally { setBusy(false); }
        }}>{t("aiTest")}</button>
        {test && <span className="tiny" data-testid="ai-test-result">{test}</span>}
      </div>
    </div>
  );
}

function DownloadDrawing({ id }: { id: string }) {
  const [, , t] = useLang();
  const [paper, setP] = useState<Paper>(getPaper);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  return (
    <span className="row download-row" onClick={(e) => e.stopPropagation()} style={{ gap: 4 }}>
      <select className="input" style={{ height: 30, width: 76 }} aria-label="Paper size" value={paper}
        onChange={(e) => { const v = e.target.value as Paper; setP(v); setPaper(v); }}>
        {PAPERS.map(([v]) => <option key={v} value={v}>{v}</option>)}
      </select>
      <button className="btn sm" disabled={busy} title={err || "PDF drawing sheet for the Panchayat / K-SMART, to be checked and signed by the engineer"}
        onClick={async () => {
          setBusy(true); setErr("");
          try { await downloadArtifact(await api.exportFile(id, "pdf", undefined, undefined, paper)); }
          catch (e) { setErr((e as Error).message); window.alert((e as Error).message); } finally { setBusy(false); }
        }}>{busy ? "…" : t("downloadDrawing")}</button>
    </span>
  );
}


function Projects({ onOpen }: { onOpen: (id: string) => void }) {
  const [, , t] = useLang();
  const [rows, setRows] = useState<Awaited<ReturnType<typeof api.projects>> | null>(null);
  const [showAll, setShowAll] = useState(false);
  const [name, setName] = useState("");
  const [state, setState] = useState("IN-KL");
  const [packs, setPacks] = useState<Pack[]>([]);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [me, setMe] = useState<{ name: string } | null>(null);
  const load = () => api.projects().then(setRows).catch((e) => setErr(e.message));
  useEffect(() => { void load(); api.jurisdictions().then(setPacks).catch(() => undefined); api.me().then(setMe).catch(() => undefined); }, []);
  const create = async (demo: boolean) => {
    setBusy(true);
    try { const p = await api.createProject(name.trim() || "Untitled project", demo, state); onOpen(p.id); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const [query, setQuery] = useState("");
  const found = (rows ?? []).filter((p) => p.name.toLowerCase().includes(query.trim().toLowerCase()));
  const plans = found.slice(0, showAll || query ? undefined : 12);
  const hour = new Date().getHours();
  const hello = t(hour < 12 ? "dMorning" : hour < 17 ? "dAfternoon" : "dEvening");
  return (
    <div className="brand dash" style={{ minHeight: "100vh" }}>
      <header className="dash-top">
        <div className="dash-top-in">
          <a className="land-logo" href="#/"><span className="brand-badge" aria-hidden>P</span>{t("appName")}</a>
          <nav className="dash-nav" aria-label="Pages">
            <a href="#/" aria-current="page">{t("myProjects")}</a><a href="#/pictures">{t("picTool")}</a><a href="#/tools">{t("tbTool")}</a>
          </nav>
          <span className="spacer" />
          <AccountMenu />
        </div>
      </header>
      <div className="dash-wrap">
        <section className="dash-banner">
          <p className="dash-hello">{hello}{me?.name ? `, ${me.name}` : ""}</p>
          <h1 className="dash-title">{t("dToday")}</h1>
          <p className="dash-lead">{t("heroText")}</p>
          <div className="dash-actions">
            <button className="btn land-cta-amber" disabled={busy} onClick={() => void create(false)}>{busy ? t("opening") : t("newHouse")}</button>
            <button className="btn land-cta-ghost" disabled={busy} onClick={() => void create(true)}>{t("sample")}</button>
          </div>
            <details className="dash-more">
              <summary className="small">{t("nameProject")}</summary>
              <div className="row" style={{ flexWrap: "wrap", marginTop: 8 }}>
                <input className="input grow" style={{ minWidth: 200 }} placeholder="Project name" value={name} onChange={(e) => setName(e.target.value)} />
                <select className="input" style={{ width: 210 }} aria-label="State" value={state} onChange={(e) => setState(e.target.value)}>
                  {packs.map((p) => <option key={p.code} value={p.code}>{p.name}{p.status === "skeleton" ? " (rules not configured)" : ""}</option>)}
                </select>
                <button className="btn primary" disabled={busy} onClick={() => void create(false)}>{t("createEnter")}</button>
                <button className="btn" disabled={busy} onClick={() => void create(true)}>{t("openSample")}</button>
              </div>
              <p className="tiny muted" style={{ margin: "6px 0 0" }}>{t("sampleNote")}</p>
            </details>
        </section>
        <div className="dash-tools">
          <a className="dash-tool" href="#/pictures" data-testid="tool-pictures">
            <span className="dash-tool-icon" aria-hidden><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M3 10l9-6 9 6v10H3z" /><path d="M9 20v-6h6v6" /></svg></span>
            <span className="col" style={{ gap: 2 }}><strong>{t("picTool")}</strong><span className="small muted">{t("picToolLead")}</span></span>
          </a>
          <a className="dash-tool" href="#/tools" data-testid="tool-toolbox">
            <span className="dash-tool-icon" aria-hidden><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M3 8h18v12H3z" /><path d="M8 8V5h8v3M3 13h18" /></svg></span>
            <span className="col" style={{ gap: 2 }}><strong>{t("tbTool")}</strong><span className="small muted">{t("tbToolLead")}</span></span>
          </a>
          <a className="dash-tool" href="#templates" onClick={(e) => { e.preventDefault(); document.getElementById("templates")?.scrollIntoView({ behavior: "smooth" }); }}>
            <span className="dash-tool-icon" aria-hidden><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z" /></svg></span>
            <span className="col" style={{ gap: 2 }}><strong>{t("designsTitle")}</strong><span className="small muted">{t("designsHelp")}</span></span>
          </a>
        </div>
      </div>
      <div className="dash-body">
        <main className="dash-main">
          {err && <div className="notice err">{err}</div>}
          <div className="dash-section-head"><h2 className="home-h2">{t("myProjects")}</h2>{rows && <span className="small muted grow">{rows.length}</span>}
            {rows && rows.length > 6 && <input className="input dash-search" type="search" placeholder={t("dFind")} aria-label={t("dFind")} value={query} onChange={(e) => setQuery(e.target.value)} />}</div>
          {query && found.length === 0 && <span className="small muted">{fmt(t("dNoMatch"), { q: query })}</span>}
          {rows === null && <div className="thinking"><i /><i /><i /> {t("dLoading")}</div>}
          {rows?.length === 0 && <div className="dash-empty card">{t("dEmpty")}</div>}
          <div className="dash-plans">
            {plans.map((p) => (
              <article key={p.id} className="dash-plan" onClick={() => onOpen(p.id)} onKeyDown={(e) => { if (e.key === "Enter") onOpen(p.id); }} tabIndex={0} aria-label={fmt(t("dOpenPlan"), { x: p.name })}>
                <PlanThumb id={p.id} revision={p.revision} />
                <div className="dash-plan-head">
                  <div className="col grow" style={{ gap: 2, minWidth: 0 }}>
                    <strong className="dash-plan-name">{p.name}</strong>
                    <span className="tiny muted">{fmt(t("dSaved"), { d: new Date(p.updated_at).toLocaleString(), n: p.revision })}</span>
                  </div>
                  {p.is_sample && <span className="chip info">{t("dSample")}</span>}
                </div>
                <div className="dash-plan-actions" onClick={(e) => e.stopPropagation()}>
                  <button className="btn primary sm" onClick={() => onOpen(p.id)}>{t("dOpen")}</button>
                  <DownloadDrawing id={p.id} />
                  <button className="btn sm ghost danger" onClick={async () => {
                    if (window.confirm(fmt(t("dDeleteConfirm"), { x: p.name }))) { await api.deleteProject(p.id); void load(); }
                  }}>{t("dDelete")}</button>
                </div>
              </article>
            ))}
          </div>
          {rows && rows.length > 12 && !showAll && !query && (
            <button className="btn ghost" style={{ alignSelf: "flex-start" }} onClick={() => setShowAll(true)}>{t("showAll")} ({rows.length})</button>
          )}
          <div className="dash-section-head" id="templates"><h2 className="home-h2">{t("designsTitle")}</h2></div>
          <p className="small muted" style={{ margin: 0 }}>{t("designsHelp")}</p>
          <Gallery busy={busy} actionLabel={t("useDesign")} onUse={async (d) => {
            setBusy(true);
            try { const p = await api.createProject(d.title, false, "IN-KL", d.id); onOpen(p.id); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
          }} />
        </main>
        <aside className="dash-side">
          <CompassClock />
          <div className="card col">
            <strong>{t("dHow")}</strong>
            <ol className="dash-steps">
              {(["how1", "how2", "how3", "how4"] as const).map((k) => (
                <li key={k}><strong className="small">{t(k)}</strong><span className="tiny muted">{t(`${k}t` as "how1t")}</span></li>
              ))}
            </ol>
          </div>
          <AiCard />
        </aside>
      </div>
    </div>
  );
}

const projectFromHash = () => (/^#\/p\/(\w+)/.exec(window.location.hash) ?? [])[1] ?? null;
const pageFromHash = () => (window.location.hash.startsWith("#/profile") ? "profile" : window.location.hash.startsWith("#/pictures") ? "pictures"
  : window.location.hash === "#/tools" ? "tools" : "home");
const picturesFromHash = () => (/^#\/pictures\/(\w+)/.exec(window.location.hash) ?? [])[1] ?? null;

export default function App() {
  return <Suspense fallback={<div className="center-screen"><div className="thinking"><i /><i /><i /></div></div>}><Screens /></Suspense>;
}

function Screens() {
  const [authed, setAuthed] = useState<boolean | null>(null);
  const [mode, setModeState] = useState<"easy" | "advanced">(() => {
    try { return (localStorage.getItem("kbp.mode") as "easy" | "advanced") || "easy"; } catch { return "easy"; }
  });
  const setMode = (m: "easy" | "advanced") => { setModeState(m); try { localStorage.setItem("kbp.mode", m); } catch { /* no storage */ } };
  const [project, setProject] = useState<string | null>(projectFromHash());
  const [page, setPage] = useState<"home" | "profile" | "pictures" | "tools">(pageFromHash());
  const [pictures, setPictures] = useState<string | null>(picturesFromHash());
  const [notice, setNotice] = useState("");
  const [guest, setGuest] = useState(window.location.hash);  // signed out: which page (landing, #/login, #/register)
  useEffect(() => {
    const ended = (e: Event) => { forgetMe(); setNotice((e as CustomEvent<string>).detail); setAuthed(false); };
    window.addEventListener(SIGNED_OUT, ended);
    return () => window.removeEventListener(SIGNED_OUT, ended);
  }, []);
  useEffect(() => {
    if (!getToken()) { setAuthed(false); return; }
    api.me().then(() => setAuthed(true)).catch(() => { setToken(null); setAuthed(false); });
  }, []);
  useEffect(() => {
    const onHash = () => { setProject(projectFromHash()); setPage(pageFromHash()); setPictures(picturesFromHash()); setGuest(window.location.hash); };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  const open = (id: string | null) => { window.location.hash = id ? `#/p/${id}` : "#/"; setProject(id); };
  if (guest === "#/privacy" || guest === "#/terms") return <LegalPage kind={guest === "#/terms" ? "terms" : "privacy"} />;
  // open to anyone, signed in or not: a plan shared with a link, and the forgotten-password pages
  if (guest.startsWith("#/s/")) return <SharedPlan token={guest.slice(4)} />;
  if (guest === "#/forgot") return <ForgotPage />;
  if (guest.startsWith("#/reset/")) return <ResetPage token={guest.slice(8)} />;
  if (authed === null) return <div className="center-screen"><div className="thinking"><i /><i /><i /></div></div>;
  if (!authed) {
    const signedIn = () => {
      if (guest === "#/login" || guest === "#/register") window.location.hash = "#/";
      setNotice(""); setAuthed(true); setProject(projectFromHash()); setPage(pageFromHash());
    };
    if (guest === "#/login" || guest === "#/register" || notice) return <AuthPage mode={guest === "#/register" ? "register" : "login"} notice={notice} onDone={signedIn} />;
    return <Landing />;
  }
  if (page === "pictures" && !project) return <HousePictures projectId={pictures} />;
  if (page === "tools" && !project) return <Toolbox />;
  if (page === "profile" && !project) return <ProfilePage onBack={() => { window.location.hash = "#/"; setPage("home"); }} />;
  if (project && mode === "easy") return <EasyWorkspace key={project} projectId={project} onExit={() => open(null)} onAdvanced={() => setMode("advanced")} />;
  if (project) return <Workspace key={project} projectId={project} onExit={() => open(null)} onOpenProject={(id) => open(id)} onEasy={() => setMode("easy")} />;
  return <Projects onOpen={open} />;
}
