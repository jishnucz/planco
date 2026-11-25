import { useEffect, useRef, useState } from "react";
import { api, signOut, type Me } from "../api";
import { useLang } from "../i18n";
import { FeedbackDialog } from "./Feedback";
import { replayTour } from "./Tour";

let mine: Promise<Me> | null = null;  // one /me request shared by every header; cleared when the session ends
export const forgetMe = () => { mine = null; };

const initials = (me: Me) => (me.name.trim() || me.email).split(/[\s@._-]+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");

/** The account button in every header: who is signed in, Profile and settings, Sign out. */
export function AccountMenu() {
  const [lang, setLang, t] = useLang();
  const [me, setMe] = useState<Me | null>(null);
  const [open, setOpen] = useState(false);
  const [fb, setFb] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { (mine ??= api.me()).then(setMe).catch(() => { mine = null; }); }, []);
  useEffect(() => {
    if (!open) return;
    box.current?.querySelector<HTMLElement>("[role=menuitem]")?.focus();
    const away = (e: PointerEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") { setOpen(false); box.current?.querySelector<HTMLElement>("button")?.focus(); } };
    document.addEventListener("pointerdown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("pointerdown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  return (
    <div className="account" ref={box}>
      <button className="avatar" aria-haspopup="menu" aria-expanded={open} aria-label={me ? `${t("acAccount")}: ${me.name || me.email}` : t("acAccount")}
        onClick={() => setOpen(!open)}>{me ? initials(me) : ""}</button>
      {open && (
        <div className="menu account-menu" role="menu">
          {me && <div className="account-who"><strong>{me.name || t("acNoName")}</strong><span className="tiny muted">{me.email}</span>
            {me.demo && <span className="tiny muted">{t("acDemo")}</span>}</div>}
          <div className="account-lang" role="group" aria-label={t("language")}>
            <span className="tiny muted">{t("language")}</span>
            {([["en", "English"], ["ml", "മലയാളം"]] as const).map(([l, label]) => (
              <button key={l} role="menuitemradio" aria-checked={lang === l} className="list-item" onClick={() => setLang(l)}>{label}</button>
            ))}
          </div>
          <button role="menuitem" className="list-item" onClick={() => { setOpen(false); window.location.hash = "#/profile"; }}>{t("profileSettings")}</button>
          {!me?.demo && <button role="menuitem" className="list-item" onClick={() => { setOpen(false); window.location.hash = "#/profile/ai"; }}>{t("aiKeyMenu")}</button>}
          <button role="menuitem" className="list-item" onClick={() => { setOpen(false); setFb(true); }}>{t("fbMenu")}</button>
          <button role="menuitem" className="list-item" onClick={() => { setOpen(false); replayTour(); }}>{t("tourAgain")}</button>
          <button role="menuitem" className="list-item" onClick={() => { setOpen(false); forgetMe(); void signOut(); }}>{t("signOut")}</button>
        </div>
      )}
      {fb && <FeedbackDialog onClose={() => { setFb(false); box.current?.querySelector<HTMLElement>("button")?.focus(); }} />}
    </div>
  );
}
