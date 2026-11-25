import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { api } from "../api";
import { useLang } from "../i18n";

/** "Send feedback" (signed in) or "Contact us" (guest: with a name and an e-mail to reply to). It reaches the people who
 *  make the app; their own address is only in the server's settings, never on a page. */
export function FeedbackDialog({ onClose, guest = false }: { onClose: () => void; guest?: boolean }) {
  const [, , t] = useLang();
  const [text, setText] = useState("");
  const [who, setWho] = useState({ name: "", email: "", website: "" });
  const [state, setState] = useState<"edit" | "busy" | "sent">("edit");
  const [err, setErr] = useState("");
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [onClose]);
  const send = async () => {
    setState("busy"); setErr("");
    // the kind of screen only (#/p, #/profile), never a plan's id
    try {
      if (guest) await api.contact(who.name.trim(), who.email.trim(), text.trim(), who.website);
      else await api.sendFeedback(text.trim(), window.location.hash.split("/").slice(0, 2).join("/"));
      setState("sent");
    }
    catch (e) { setErr((e as Error).message); setState("edit"); }
  };
  // into <body>: the headers' backdrop blur would otherwise hold a fixed overlay inside the header
  return createPortal(
    <div className="modal-back" onPointerDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="fb-title" style={{ width: "min(520px, 100%)" }} data-testid="feedback">
        <div className="modal-head"><strong id="fb-title">{t(guest ? "contactTitle" : "fbTitle")}</strong></div>
        <div className="modal-body">
          {state === "sent" ? <p role="status" style={{ margin: 0 }}>{t("fbThanks")}</p> : (<>
            <p className="small muted" style={{ margin: 0 }}>{t(guest ? "contactHelp" : "fbHelp")}</p>
            {guest && (<>
              <label className="field">{t("contactName")}<input className="input" autoFocus autoComplete="name" maxLength={100} value={who.name} onChange={(e) => setWho({ ...who, name: e.target.value })} /></label>
              <label className="field">{t("contactEmail")}<input className="input" type="email" autoComplete="email" maxLength={200} value={who.email} onChange={(e) => setWho({ ...who, email: e.target.value })} /></label>
              {/* left empty by people; robots that fill every field are quietly ignored */}
              <input className="hp-field" tabIndex={-1} autoComplete="off" aria-hidden="true" value={who.website} onChange={(e) => setWho({ ...who, website: e.target.value })} name="website" />
            </>)}
            <label className="field">{t("fbLabel")}
              <textarea className="input" rows={5} maxLength={2000} autoFocus={!guest} value={text} onChange={(e) => setText(e.target.value)} /></label>
            {err && <div className="notice err small" role="alert">{err}</div>}
          </>)}
        </div>
        <div className="modal-foot">
          {state === "sent" ? <button className="btn primary" autoFocus onClick={onClose}>{t("fbClose")}</button> : (<>
            <button className="btn" onClick={onClose}>{t("fbCancel")}</button>
            <button className="btn primary" disabled={state === "busy" || text.trim().length < (guest ? 10 : 3) || (guest && (!who.name.trim() || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(who.email.trim())))} onClick={() => void send()}>{t("fbSend")}</button>
          </>)}
        </div>
      </div>
    </div>, document.body);
}
