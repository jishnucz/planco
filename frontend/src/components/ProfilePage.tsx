import { useEffect, useRef, useState } from "react";
import { api, downloadMyData, signOut, type AiKeys, type AISettings, type Profile } from "../api";
import { useLang } from "../i18n";
import { AccountMenu } from "./AccountMenu";
import { LangSwitch } from "./Landing";

const PROVIDERS: [string, string, string][] = [
  ["gemini", "Google Gemini", "https://aistudio.google.com/apikey"],
  ["groq", "Groq", "https://console.groq.com/keys"],
  ["nvidia", "NVIDIA (build.nvidia.com)", "https://build.nvidia.com"],
  ["huggingface", "Hugging Face", "https://huggingface.co/settings/tokens"],
  ["anthropic", "Claude (Anthropic)", "https://console.anthropic.com"],
  ["openai_compatible", "Other OpenAI-compatible service", ""],
];

const DETAILS = ["name", "phone", "role", "licence_no", "office_address", "company"] as const;

// the page's words: [English, Malayalam]
const P = {
  title: ["Profile and settings", "പ്രൊഫൈലും ക്രമീകരണങ്ങളും"], back: ["← My house plans", "← എന്റെ വീട് പ്ലാനുകൾ"],
  demo: ["This is the shared demo account, so its details and password cannot be changed. Create your own account to keep your details.",
    "ഇത് എല്ലാവരും പങ്കിടുന്ന ഡെമോ അക്കൗണ്ടാണ്; ഇതിലെ വിവരങ്ങളും പാസ്‌വേഡും മാറ്റാനാവില്ല. നിങ്ങളുടെ വിവരങ്ങൾ സൂക്ഷിക്കാൻ സ്വന്തം അക്കൗണ്ട് ഉണ്ടാക്കുക."],
  details: ["Your details", "നിങ്ങളുടെ വിവരങ്ങൾ"], name: ["Name", "പേര്"], email: ["Email", "ഇമെയിൽ"], phone: ["Phone", "ഫോൺ"], role: ["I am a", "ഞാൻ"],
  owner: ["House owner", "വീട്ടുടമ"], contractor: ["Contractor", "കോൺട്രാക്ടർ"], engineer: ["Registered engineer", "രജിസ്റ്റേർഡ് എഞ്ചിനീയർ"],
  licensee: ["Building licensee", "ബിൽഡിംഗ് ലൈസൻസി"], draftsman: ["Draftsman", "ഡ്രാഫ്റ്റ്സ്മാൻ"], other: ["Other", "മറ്റുള്ളവ"],
  licence: ["Registration / licence number", "രജിസ്ട്രേഷൻ / ലൈസൻസ് നമ്പർ"], company: ["Firm / company", "സ്ഥാപനം / കമ്പനി"], office: ["Office address", "ഓഫീസ് വിലാസം"],
  signNote: ["Your name and licence number are printed under \"Signature of engineer / licensee\" on drawings you download, unless the project names another engineer.",
    "ഡൗൺലോഡ് ചെയ്യുന്ന ഡ്രോയിംഗുകളിൽ \"Signature of engineer / licensee\" എന്നതിന് താഴെ നിങ്ങളുടെ പേരും ലൈസൻസ് നമ്പറും അച്ചടിക്കും; പ്രോജക്റ്റിൽ മറ്റൊരു എഞ്ചിനീയറെ നൽകിയിട്ടുണ്ടെങ്കിൽ ആ പേര്."],
  save: ["Save details", "വിവരങ്ങൾ സേവ് ചെയ്യുക"], cancel: ["Cancel", "റദ്ദാക്കുക"], unsaved: ["You have unsaved changes.", "സേവ് ചെയ്യാത്ത മാറ്റങ്ങളുണ്ട്."],
  saved: ["Your details are saved.", "വിവരങ്ങൾ സേവ് ചെയ്തു."], leave: ["Your changes are not saved. Leave without saving?", "മാറ്റങ്ങൾ സേവ് ചെയ്തിട്ടില്ല. സേവ് ചെയ്യാതെ പോകണോ?"],
  pwTitle: ["Change password", "പാസ്‌വേഡ് മാറ്റുക"],
  pwNote: ["Other phones and computers signed in to this account are signed out when the password changes.", "പാസ്‌വേഡ് മാറ്റുമ്പോൾ ഈ അക്കൗണ്ടിൽ ലോഗിൻ ചെയ്ത മറ്റ് ഫോണുകളും കമ്പ്യൂട്ടറുകളും ലോഗ് ഔട്ട് ആകും."],
  pwCurrent: ["Current password", "ഇപ്പോഴത്തെ പാസ്‌വേഡ്"], pwNew: ["New password (at least 8 characters)", "പുതിയ പാസ്‌വേഡ് (കുറഞ്ഞത് 8 അക്ഷരങ്ങൾ)"],
  pwDone: ["Password changed. Other devices were signed out.", "പാസ്‌വേഡ് മാറ്റി. മറ്റ് ഉപകരണങ്ങൾ ലോഗ് ഔട്ട് ആയി."],
  devTitle: ["Signed-in devices", "ലോഗിൻ ചെയ്ത ഉപകരണങ്ങൾ"],
  devNote: ["Lost a phone, or used a shared computer? Sign out everywhere, this device included. Your plans are kept.", "ഫോൺ നഷ്ടപ്പെട്ടോ, പൊതു കമ്പ്യൂട്ടർ ഉപയോഗിച്ചോ? ഈ ഉപകരണം ഉൾപ്പെടെ എല്ലായിടത്തുനിന്നും ലോഗ് ഔട്ട് ചെയ്യുക. പ്ലാനുകൾ നഷ്ടപ്പെടില്ല."],
  devConfirm: ["Sign out on every phone and computer, including this one?", "ഇത് ഉൾപ്പെടെ എല്ലാ ഫോണുകളിലും കമ്പ്യൂട്ടറുകളിലും ലോഗ് ഔട്ട് ചെയ്യണോ?"],
  devBtn: ["Sign out of all devices", "എല്ലാ ഉപകരണങ്ങളിൽ നിന്നും ലോഗ് ഔട്ട്"],
  aiTitle: ["AI service (optional)", "AI സേവനം (ഐച്ഛികം)"],
  aiNote: ["Without a key the app still designs, edits and exports, and the assistant understands common requests. A key adds free-form requests and reading photos of paper sketches. Free keys are available from Gemini and Groq.",
    "കീ ഇല്ലാതെയും ആപ്പ് ഡിസൈൻ ചെയ്യും, മാറ്റം വരുത്തും, എക്സ്പോർട്ട് ചെയ്യും; സാധാരണ ആവശ്യങ്ങൾ അസിസ്റ്റന്റ് മനസ്സിലാക്കും. കീ ഉണ്ടെങ്കിൽ സ്വതന്ത്രമായ ആവശ്യങ്ങളും പേപ്പർ സ്കെച്ചുകളുടെ ഫോട്ടോ വായനയും സാധ്യമാകും. Gemini, Groq എന്നിവയിൽ നിന്ന് സൗജന്യ കീ ലഭിക്കും."],
  nowUsing: ["Now using:", "ഇപ്പോൾ ഉപയോഗിക്കുന്നത്:"], offline: ["offline assistant (no key)", "ഓഫ്‌ലൈൻ അസിസ്റ്റന്റ് (കീ ഇല്ല)"],
  notEditable: ["Keys can only be changed on the computer that runs the server (open the app there), or in the file backend/.env.",
    "സെർവർ പ്രവർത്തിക്കുന്ന കമ്പ്യൂട്ടറിൽ (അവിടെ ആപ്പ് തുറന്ന്) അല്ലെങ്കിൽ backend/.env ഫയലിൽ മാത്രമേ കീ മാറ്റാനാകൂ."],
  service: ["Service", "സേവനം"], apiKey: ["API key", "API കീ"], keySaved: [" (key saved)", " (കീ സേവ് ചെയ്തു)"],
  phSaved: ["•••••••• (saved; paste a new one to replace)", "•••••••• (സേവ് ചെയ്തു; മാറ്റാൻ പുതിയത് പേസ്റ്റ് ചെയ്യുക)"], phPaste: ["paste the key here", "കീ ഇവിടെ പേസ്റ്റ് ചെയ്യുക"],
  model: ["Model", "മോഡൽ"], getKey: ["Get a key at", "കീ ഇവിടെ നിന്ന് എടുക്കാം:"], stored: [". It is stored only in backend/.env on this computer.", ". ഇത് ഈ കമ്പ്യൂട്ടറിലെ backend/.env-ൽ മാത്രം സൂക്ഷിക്കുന്നു."],
  saveKey: ["Save key", "കീ സേവ് ചെയ്യുക"], keyDone: ["Key saved. Press Test to check it.", "കീ സേവ് ചെയ്തു. പരിശോധിക്കാൻ ടെസ്റ്റ് അമർത്തുക."],
  removeKey: ["Remove key", "കീ നീക്കം ചെയ്യുക"], keyRemoved: ["Key removed.", "കീ നീക്കം ചെയ്തു."], test: ["Test AI connection", "AI കണക്ഷൻ പരിശോധിക്കുക"],
  testing: ["Testing…", "പരിശോധിക്കുന്നു…"], working: ["Working", "പ്രവർത്തിക്കുന്നു"], notWorking: ["Not working", "പ്രവർത്തിക്കുന്നില്ല"],
  fallback: ["If the main service is busy, try the other services I saved a key for", "പ്രധാന സേവനം തിരക്കിലാണെങ്കിൽ, കീ സേവ് ചെയ്ത മറ്റ് സേവനങ്ങൾ പരീക്ഷിക്കുക"],
} as const;
// profileProblems' messages (kept in English for its tests), shown in Malayalam
const PROBLEM_ML: Record<string, string> = {
  "Enter your name.": "പേര് നൽകുക.", "Use digits, spaces, - and a leading + only.": "അക്കങ്ങളും സ്പേസും - ചിഹ്നവും തുടക്കത്തിൽ + ഉം മാത്രം.",
  "Needed: it is printed under the signature on your drawings.": "ആവശ്യമാണ്: ഡ്രോയിംഗുകളിൽ ഒപ്പിന് താഴെ ഇത് അച്ചടിക്കും.",
};

/** What is wrong with the details, by field. */
export function profileProblems(p: Profile): Partial<Record<keyof Profile, string>> {
  const out: Partial<Record<keyof Profile, string>> = {};
  if (!p.name.trim()) out.name = "Enter your name.";
  if (p.phone.trim() && !/^\+?[\d\s-]{6,20}$/.test(p.phone.trim())) out.phone = "Use digits, spaces, - and a leading + only.";
  if ((p.role === "engineer" || p.role === "licensee") && !p.licence_no.trim()) out.licence_no = "Needed: it is printed under the signature on your drawings.";
  return out;
}

export function ProfilePage({ onBack }: { onBack: () => void }) {
  const [lang, , t] = useLang();
  const w = (k: keyof typeof P) => P[k][lang === "ml" ? 1 : 0];
  const [saved, setSaved] = useState<Profile | null>(null);
  const [p, setP] = useState<Profile | null>(null);
  const [msg, setMsg] = useState<{ text: string; err?: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [pw, setPw] = useState({ current: "", next: "" });
  const [ai, setAi] = useState<AISettings | null>(null);
  const [prov, setProv] = useState("gemini");
  const [key, setKey] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [modelName, setModelName] = useState("");
  const [test, setTest] = useState("");
  useEffect(() => {
    api.profile().then((x) => { setSaved(x); setP(x); }).catch((e) => setMsg({ text: e.message, err: true }));
    api.aiSettings().then((s) => { setAi(s); if (s.provider !== "offline") setProv(s.provider); }).catch(() => undefined);
  }, []);
  const run = async (fn: () => Promise<void>) => {
    setBusy(true); setMsg(null);
    try { await fn(); } catch (e) { setMsg({ text: (e as Error).message, err: true }); } finally { setBusy(false); }
  };
  const dirty = !!p && !!saved && DETAILS.some((k) => p[k] !== saved[k]);
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  if (!p || !saved) return <div className="center-screen"><div className="thinking"><i /><i /><i /></div></div>;
  const set = (k: keyof Profile, v: string) => setP({ ...p, [k]: v });
  const signs = p.role === "engineer" || p.role === "licensee";
  const problems = profileProblems(p);
  const demo = !!saved.demo;
  const back = () => { if (!dirty || window.confirm(w("leave"))) onBack(); };
  const fieldErr = (k: keyof Profile) => problems[k] && <span className="field-err" id={`err-${k}`}>{lang === "ml" ? PROBLEM_ML[problems[k]!] ?? problems[k] : problems[k]}</span>;
  const invalid = (k: keyof Profile) => ({ "aria-invalid": !!problems[k], "aria-describedby": problems[k] ? `err-${k}` : undefined });
  const link = PROVIDERS.find((x) => x[0] === prov)?.[2];
  return (
    <div className="brand dash" style={{ minHeight: "100vh" }}>
      <header className="dash-top">
        <div className="dash-top-in">
          <button className="btn ghost" onClick={back}>{w("back")}</button>
          <strong className="grow">{w("title")}</strong>
          <AccountMenu />
        </div>
      </header>
      <div className="projects profile-page">
        {msg && <div className={"notice" + (msg.err ? " err" : "")} role="status">{msg.text}</div>}
        {demo && <div className="notice">{w("demo")}</div>}

        <section className="card col" id="language">
          <h2>{t("language")}</h2>
          <p className="small muted" style={{ margin: 0 }}>{t("languageHelp")}</p>
          <LangSwitch />
        </section>

        <AiKeyCard demo={demo} />

        <section className="card col">
          <h2>{w("details")}</h2>
          <fieldset className="form-grid plain" disabled={demo || busy}>
            <label className="field">{w("name")}<input className="input" value={p.name} onChange={(e) => set("name", e.target.value)} autoComplete="name" {...invalid("name")} />{fieldErr("name")}</label>
            <label className="field">{w("email")}<input className="input" value={p.email} disabled /></label>
            <label className="field">{w("phone")}<input className="input" value={p.phone} onChange={(e) => set("phone", e.target.value)} inputMode="tel" autoComplete="tel" {...invalid("phone")} />{fieldErr("phone")}</label>
            <label className="field">{w("role")}
              <select className="input" value={p.role} onChange={(e) => set("role", e.target.value)}>
                <option value="owner">{w("owner")}</option><option value="contractor">{w("contractor")}</option>
                <option value="engineer">{w("engineer")}</option><option value="licensee">{w("licensee")}</option>
                <option value="draftsman">{w("draftsman")}</option><option value="other">{w("other")}</option>
              </select></label>
            {(signs || p.licence_no) && <label className="field">{w("licence")}<input className="input" value={p.licence_no} onChange={(e) => set("licence_no", e.target.value)} {...invalid("licence_no")} />{fieldErr("licence_no")}</label>}
            <label className="field">{w("company")}<input className="input" value={p.company} onChange={(e) => set("company", e.target.value)} /></label>
            <label className="field wide">{w("office")}<textarea className="input" rows={2} value={p.office_address} onChange={(e) => set("office_address", e.target.value)} /></label>
          </fieldset>
          {signs && <p className="tiny muted" style={{ margin: 0 }}>{w("signNote")}</p>}
          {dirty && (
            <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
              <button className="btn primary" disabled={busy || Object.keys(problems).length > 0} onClick={() => void run(async () => {
                const r = await api.saveProfile({ name: p.name.trim(), phone: p.phone.trim(), role: p.role, licence_no: p.licence_no.trim(), office_address: p.office_address, company: p.company });
                setSaved(r); setP(r);
                setMsg({ text: w("saved") });
              })}>{w("save")}</button>
              <button className="btn" disabled={busy} onClick={() => { setP(saved); setMsg(null); }}>{w("cancel")}</button>
              <span className="tiny muted">{w("unsaved")}</span>
            </div>
          )}
        </section>

        <section className="card col">
          <h2>{w("pwTitle")}</h2>
          <p className="small muted" style={{ margin: 0 }}>{w("pwNote")}</p>
          <fieldset className="form-grid plain" disabled={demo}>
            <label className="field">{w("pwCurrent")}<input className="input" type="password" value={pw.current} autoComplete="current-password" onChange={(e) => setPw({ ...pw, current: e.target.value })} /></label>
            <label className="field">{w("pwNew")}<input className="input" type="password" value={pw.next} minLength={8} autoComplete="new-password" onChange={(e) => setPw({ ...pw, next: e.target.value })} /></label>
          </fieldset>
          <div><button className="btn" disabled={demo || busy || !pw.current || pw.next.length < 8} onClick={() => void run(async () => {
            await api.changePassword(pw.current, pw.next); setPw({ current: "", next: "" }); setMsg({ text: w("pwDone") });
          })}>{w("pwTitle")}</button></div>
        </section>

        <section className="card col">
          <h2>{w("devTitle")}</h2>
          <p className="small muted" style={{ margin: 0 }}>{w("devNote")}</p>
          <div><button className="btn" disabled={demo || busy} onClick={() => {
            if (window.confirm(w("devConfirm"))) void run(async () => { await api.logoutAll(); await signOut(); });
          }}>{w("devBtn")}</button></div>
        </section>

        {ai?.editable && <section className="card col" data-testid="ai-settings">  {/* the server's own key: only on the computer that runs it */}
          <h2>{w("aiTitle")}</h2>
          <p className="small muted" style={{ margin: 0 }}>{w("aiNote")}</p>
          {ai && <div className="small">{w("nowUsing")} <strong>{ai.provider === "offline" ? w("offline") : `${ai.provider}${ai.model ? ` · ${ai.model}` : ""}`}</strong></div>}
          {ai && !ai.editable && <div className="notice small">{w("notEditable")}</div>}
          {ai?.editable && (<>
            <div className="form-grid">
              <label className="field">{w("service")}
                <select className="input" value={prov} onChange={(e) => setProv(e.target.value)}>
                  {PROVIDERS.map(([v, label]) => <option key={v} value={v}>{label}{ai.keys[v] ? w("keySaved") : ""}</option>)}
                </select></label>
              <label className="field">{w("apiKey")}<input className="input mono" type="password" value={key} placeholder={ai.keys[prov] ? w("phSaved") : w("phPaste")}
                autoComplete="off" onChange={(e) => setKey(e.target.value)} /></label>
              {prov === "openai_compatible" && (<>
                <label className="field">Base URL<input className="input mono" value={baseUrl} placeholder="https://…/v1" onChange={(e) => setBaseUrl(e.target.value)} /></label>
                <label className="field">{w("model")}<input className="input mono" value={modelName} onChange={(e) => setModelName(e.target.value)} /></label>
              </>)}
            </div>
            {link && <p className="tiny muted" style={{ margin: 0 }}>{w("getKey")} <a href={link} target="_blank" rel="noreferrer">{link}</a>{w("stored")}</p>}
            <div className="row" style={{ flexWrap: "wrap" }}>
              <button className="btn primary" disabled={busy || !key.trim()} onClick={() => void run(async () => {
                setAi(await api.saveAiSettings(prov, key.trim(), baseUrl, modelName)); setKey(""); setMsg({ text: w("keyDone") });
              })}>{w("saveKey")}</button>
              {ai.keys[prov] && <button className="btn ghost danger" disabled={busy} onClick={() => void run(async () => {
                setAi(await api.saveAiSettings(prov, "")); setMsg({ text: w("keyRemoved") });
              })}>{w("removeKey")}</button>}
              <button className="btn" disabled={busy} onClick={() => void run(async () => {
                setTest(w("testing"));
                const r = await api.aiTest();
                setTest(r.ok ? `${w("working")} (${r.provider}${r.latency_ms ? `, ${r.latency_ms} ms` : ""})` : `${w("notWorking")}: ${r.message ?? r.provider}`);
              })}>{w("test")}</button>
              {test && <span className="small" data-testid="ai-test-result">{test}</span>}
            </div>
            <label className="check small"><input type="checkbox" checked={ai.fallback} disabled={busy} onChange={(e) => void run(async () => {
              setAi(await api.saveAiSettings(prov, "", "", "", e.target.checked));
            })} />{w("fallback")}</label>
          </>)}
        </section>}

        {!demo && <YourData />}
      </div>
    </div>
  );
}

/** Download everything stored for this account, or delete the account with all its plans (needs the password). */
function YourData() {
  const [, , t] = useLang();
  const [pw, setPw] = useState("");
  const [sure, setSure] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  return (
    <section className="card col" id="your-data">
      <h2>{t("yourData")}</h2>
      <p className="small muted" style={{ margin: 0 }}>{t("yourDataHelp")}</p>
      <div><button className="btn" disabled={busy} onClick={() => void downloadMyData().catch((e) => setErr((e as Error).message))}>{t("downloadData")}</button></div>
      <details className="danger-zone">
        <summary>{t("deleteAccount")}</summary>
        <p className="small" style={{ margin: "8px 0" }}>{t("deleteAccountHelp")}</p>
        <label className="field">{t("yourPassword")}<input className="input" type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="current-password" /></label>
        <label className="check small"><input type="checkbox" checked={sure} onChange={(e) => setSure(e.target.checked)} />{t("deleteSure")}</label>
        <button className="btn danger" disabled={busy || !sure || !pw} onClick={() => void (async () => {
          setBusy(true); setErr("");
          try { await api.deleteAccount(pw); await signOut(); window.location.hash = "#/"; } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
        })()}>{t("deleteNow")}</button>
      </details>
      {err && <div className="notice err" role="alert">{err}</div>}
    </section>
  );
}

const K = {
  title: ["Your AI key (optional)", "നിങ്ങളുടെ AI കീ (ഐച്ഛികം)"],
  help: ["With your own key from one of these services (Gemini and Groq have a free tier; Claude and OpenRouter are paid by use), the assistant understands plain sentences, reads photos of hand sketches and, with Gemini, makes lifelike pictures. Without a key, plans, checks, 3D and drawings all still work.",
    "ഈ സേവനങ്ങളിലൊന്നിന്റെ നിങ്ങളുടെ സ്വന്തം കീ ഉണ്ടെങ്കിൽ (Gemini-ക്കും Groq-നും സൗജന്യ പ്ലാനുണ്ട്; Claude-ഉം OpenRouter-ഉം ഉപയോഗത്തിനനുസരിച്ച് പണം ഈടാക്കും) അസിസ്റ്റന്റ് സാധാരണ വാക്യങ്ങൾ മനസ്സിലാക്കും, കൈകൊണ്ട് വരച്ച സ്കെച്ചിന്റെ ഫോട്ടോ വായിക്കും, Gemini ഉപയോഗിച്ച് യഥാർത്ഥം പോലുള്ള ചിത്രങ്ങളും ഉണ്ടാക്കും. കീ ഇല്ലെങ്കിലും പ്ലാൻ, പരിശോധനകൾ, 3D, ഡ്രോയിംഗുകൾ എല്ലാം പ്രവർത്തിക്കും."],
  privacy: ["Your plans, messages and photos are sent to the service you choose. On a free key the service may use them to improve its products (Google says so for Gemini's free tier). Your key is stored encrypted, is used only for your own requests, and is never shown again.",
    "നിങ്ങളുടെ പ്ലാനുകളും സന്ദേശങ്ങളും ഫോട്ടോകളും നിങ്ങൾ തിരഞ്ഞെടുക്കുന്ന സേവനത്തിലേക്ക് അയയ്ക്കും. സൗജന്യ കീ ആണെങ്കിൽ ആ സേവനം അവ സ്വന്തം ഉൽപ്പന്നങ്ങൾ മെച്ചപ്പെടുത്താൻ ഉപയോഗിച്ചേക്കാം (Gemini-യുടെ സൗജന്യ പ്ലാനിനെക്കുറിച്ച് Google അങ്ങനെ പറയുന്നു). നിങ്ങളുടെ കീ എൻക്രിപ്റ്റ് ചെയ്ത് സൂക്ഷിക്കും, നിങ്ങളുടെ അഭ്യർത്ഥനകൾക്ക് മാത്രം ഉപയോഗിക്കും, പിന്നീട് ഒരിക്കലും കാണിക്കില്ല."],
  service: ["Service", "സേവനം"],
  key: ["Your key", "നിങ്ങളുടെ കീ"],
  paste: ["Paste your key here", "നിങ്ങളുടെ കീ ഇവിടെ ഒട്ടിക്കുക"],
  getKey: ["Get a key", "കീ നേടുക"],
  save: ["Save key", "കീ സേവ് ചെയ്യുക"],
  saved: ["Saved. Your AI requests now use this key.", "സേവ് ചെയ്തു. ഇനി നിങ്ങളുടെ AI അഭ്യർത്ഥനകൾ ഈ കീ ഉപയോഗിക്കും."],
  removed: ["Key removed.", "കീ നീക്കി."],
  inUse: ["in use", "ഉപയോഗത്തിൽ"],
  remove: ["Remove", "നീക്കുക"],
  cannot: ["This server cannot keep AI keys yet.", "ഈ സെർവറിന് ഇപ്പോൾ AI കീകൾ സൂക്ഷിക്കാൻ കഴിയില്ല."],
  demo: ["The shared demo account cannot save keys.", "പൊതു ഡെമോ അക്കൗണ്ടിൽ കീ സേവ് ചെയ്യാൻ കഴിയില്ല."],
} as const;
const GET_KEY: Record<string, string> = {
  gemini: "https://aistudio.google.com/apikey", groq: "https://console.groq.com/keys",
  anthropic: "https://console.anthropic.com/settings/keys", openrouter: "https://openrouter.ai/settings/keys",
  nvidia: "https://build.nvidia.com", huggingface: "https://huggingface.co/settings/tokens",
};

/** The person's own AI key: saved encrypted on the server, shown only as its last four characters. */
function AiKeyCard({ demo }: { demo: boolean }) {
  const [lang] = useLang();
  const L = lang === "ml" ? 1 : 0;
  const [info, setInfo] = useState<AiKeys | null>(null);
  const [provider, setProvider] = useState("gemini");
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ text: string; err?: boolean } | null>(null);
  const card = useRef<HTMLElement>(null);
  useEffect(() => { api.myAi().then(setInfo).catch(() => undefined); }, []);
  useEffect(() => {  // opened from "Your AI key" (account menu, assistant): bring the card into view, ready to paste
    if (!info || window.location.hash !== "#/profile/ai") return;
    card.current?.scrollIntoView({ block: "center" });
    card.current?.querySelector<HTMLInputElement>("input")?.focus({ preventScroll: true });
  }, [info]);
  const run = async (f: () => Promise<AiKeys>, done: string) => {
    setBusy(true); setNote(null);
    try { setInfo(await f()); setKey(""); setNote({ text: done }); } catch (e) { setNote({ text: (e as Error).message, err: true }); } finally { setBusy(false); }
  };
  if (!info) return null;
  const off = demo || !info.can_save;
  return (
    <section className="card col" id="ai-key" data-testid="ai-key" ref={card}>
      <h2>{K.title[L]}</h2>
      <p className="small muted" style={{ margin: 0 }}>{K.help[L]}</p>
      <p className="small" style={{ margin: 0 }}>{K.privacy[L]}</p>
      {Object.keys(info.saved).length > 0 && (
        <ul className="plain col" style={{ gap: 6, margin: 0, padding: 0, listStyle: "none" }}>
          {info.providers.filter((p) => info.saved[p.id]).map((p) => (
            <li key={p.id} className="row" style={{ gap: 8 }}>
              <span className="grow">{p.name} <span className="mono muted">{info.saved[p.id]}</span>{info.use === p.id && <span className="chip info" style={{ marginLeft: 8 }}>{K.inUse[L]}</span>}</span>
              <button className="btn sm" disabled={busy} onClick={() => void run(() => api.removeAiKey(p.id), K.removed[L])}>{K.remove[L]}</button>
            </li>
          ))}
        </ul>
      )}
      {off ? <div className="notice small">{demo ? K.demo[L] : K.cannot[L]}</div> : (
        <form className="form-grid plain" onSubmit={(e) => { e.preventDefault(); void run(() => api.saveAiKey(provider, key.trim()), K.saved[L]); }}>
          <label className="field">{K.service[L]}
            <select className="input" value={provider} onChange={(e) => setProvider(e.target.value)}>
              {info.providers.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </label>
          <label className="field">{K.key[L]}
            <input className="input mono" type="password" autoComplete="off" spellCheck={false} value={key} placeholder={K.paste[L]} onChange={(e) => setKey(e.target.value)} />
          </label>
          <div className="row" style={{ gap: 8 }}>
            <button className="btn primary" type="submit" disabled={busy || key.trim().length < 10}>{K.save[L]}</button>
            <a className="small" href={GET_KEY[provider]} target="_blank" rel="noreferrer">{K.getKey[L]}</a>
          </div>
        </form>
      )}
      {note && <div className={"notice small" + (note.err ? " err" : "")} role="status">{note.text}</div>}
    </section>
  );
}
