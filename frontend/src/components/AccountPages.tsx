import { useState } from "react";
import { api } from "../api";
import { useLang } from "../i18n";
import { GuestSettings } from "./Landing";

const W = {
  forgotTitle: ["Forgot your password?", "പാസ്‌വേഡ് മറന്നോ?"],
  forgotLead: ["Enter the email you signed up with. We will send a link to set a new password; it works for one hour.",
    "രജിസ്റ്റർ ചെയ്ത ഇമെയിൽ നൽകുക. പുതിയ പാസ്‌വേഡ് സജ്ജമാക്കാനുള്ള ലിങ്ക് അയയ്ക്കും; ഒരു മണിക്കൂർ മാത്രം പ്രവർത്തിക്കും."],
  email: ["Email", "ഇമെയിൽ"],
  send: ["Send the link", "ലിങ്ക് അയയ്ക്കുക"],
  sent: ["If an account exists for this email, a link to set a new password has been sent. Check your inbox and spam folder. No email? Ask whoever runs this PlanCo to reset it for you.",
    "ഈ ഇമെയിലിന് അക്കൗണ്ടുണ്ടെങ്കിൽ പുതിയ പാസ്‌വേഡിനുള്ള ലിങ്ക് അയച്ചിട്ടുണ്ട്. ഇൻബോക്സും സ്പാം ഫോൾഡറും നോക്കുക. ഇമെയിൽ കിട്ടിയില്ലെങ്കിൽ ഈ PlanCo നടത്തുന്നയാളോട് റീസെറ്റ് ചെയ്യാൻ പറയുക."],
  back: ["Back to sign in", "സൈൻ ഇൻ പേജിലേക്ക്"],
  resetTitle: ["Set a new password", "പുതിയ പാസ്‌വേഡ്"],
  newPw: ["New password (at least 8 characters)", "പുതിയ പാസ്‌വേഡ് (കുറഞ്ഞത് 8 അക്ഷരങ്ങൾ)"],
  again: ["The same password again", "അതേ പാസ്‌വേഡ് വീണ്ടും"],
  mismatch: ["The two passwords are not the same.", "രണ്ട് പാസ്‌വേഡുകളും ഒന്നല്ല."],
  save: ["Save the new password", "പുതിയ പാസ്‌വേഡ് സേവ് ചെയ്യുക"],
  done: ["Your password is changed. Sign in with the new one; other devices were signed out.",
    "പാസ്‌വേഡ് മാറ്റി. പുതിയ പാസ്‌വേഡ് ഉപയോഗിച്ച് സൈൻ ഇൻ ചെയ്യുക; മറ്റ് ഉപകരണങ്ങളിൽ നിന്ന് സൈൻ ഔട്ട് ആയി."],
  signIn: ["Sign in", "സൈൻ ഇൻ"],
} as const;

function Frame({ children }: { children: React.ReactNode }) {
  const [, , t] = useLang();
  return (
    <div className="brand legal-page">
      <header className="land-nav"><div className="land-nav-in">
        <a className="land-logo" href="#/"><span className="brand-badge" aria-hidden>P</span><span className="land-logo-text">{t("appName")}</span></a>
        <div className="land-auth"><GuestSettings /></div>
      </div></header>
      <main className="auth-main account-page">{children}</main>
    </div>
  );
}

/** #/forgot: ask for a link to set a new password. */
export function ForgotPage() {
  const [lang] = useLang();
  const w = (k: keyof typeof W) => W[k][lang === "ml" ? 1 : 0];
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [err, setErr] = useState("");
  return (
    <Frame>
      <form className="auth-card col" onSubmit={async (e) => {
        e.preventDefault(); setBusy(true); setErr("");
        try { await api.forgot(email); setDone(true); } catch (ex) { setErr((ex as Error).message); } finally { setBusy(false); }
      }}>
        <h1>{w("forgotTitle")}</h1>
        {done ? <div className="notice" role="status">{w("sent")}</div> : <>
          <p className="small muted" style={{ margin: 0 }}>{w("forgotLead")}</p>
          <label className="field">{w("email")}<input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" /></label>
          <button className="btn primary brand-cta" disabled={busy} type="submit">{w("send")}</button>
        </>}
        {err && <div className="notice err" role="alert">{err}</div>}
        <p className="small auth-switch"><a href="#/login">{w("back")}</a></p>
      </form>
    </Frame>
  );
}

/** #/reset/<token>: the link from the email. */
export function ResetPage({ token }: { token: string }) {
  const [lang] = useLang();
  const w = (k: keyof typeof W) => W[k][lang === "ml" ? 1 : 0];
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [err, setErr] = useState("");
  return (
    <Frame>
      <form className="auth-card col" onSubmit={async (e) => {
        e.preventDefault(); setErr("");
        if (pw !== pw2) { setErr(w("mismatch")); return; }
        setBusy(true);
        try { await api.resetPassword(token, pw); setDone(true); } catch (ex) { setErr((ex as Error).message); } finally { setBusy(false); }
      }}>
        <h1>{w("resetTitle")}</h1>
        {done ? <><div className="notice" role="status">{w("done")}</div><a className="btn primary brand-cta" href="#/login">{w("signIn")}</a></> : <>
          <label className="field">{w("newPw")}<input className="input" type="password" required minLength={8} value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" /></label>
          <label className="field">{w("again")}<input className="input" type="password" required minLength={8} value={pw2} onChange={(e) => setPw2(e.target.value)} autoComplete="new-password" /></label>
          <button className="btn primary brand-cta" disabled={busy} type="submit">{w("save")}</button>
        </>}
        {err && <div className="notice err" role="alert">{err}</div>}
      </form>
    </Frame>
  );
}
