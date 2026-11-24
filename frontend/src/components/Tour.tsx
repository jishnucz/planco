import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useLang } from "../i18n";

/** One bubble: `at` is a list of selectors, the first one visible is pointed at (the rail on wide screens, the steps on phones). */
export interface TourStep { at: string; title: [string, string]; text: [string, string] }

const KEY = "kbp.tour";
export const tourSeen = () => { try { return localStorage.getItem(KEY) === "done"; } catch { return true; } };
const markSeen = () => { try { localStorage.setItem(KEY, "done"); } catch { /* private window: it shows again next time */ } };
/** "Show the guide again" from the account menu: the open plan shows it now, else the next plan opened. */
export const replayTour = () => { try { localStorage.removeItem(KEY); } catch { /* ignore */ } window.dispatchEvent(new Event("kbp-tour")); };

const B = { skip: ["Skip", "ഒഴിവാക്കുക"], back: ["Back", "പിന്നോട്ട്"], next: ["Next", "അടുത്തത്"], done: ["Got it", "ശരി"] } as const;

/** A few bubbles pointing at the real controls the first time a plan is opened. Next / Back / Skip; Escape skips. */
export function Tour({ steps, onClose }: { steps: TourStep[]; onClose: () => void }) {
  const [lang] = useLang();
  const L = lang === "ml" ? 1 : 0;
  const [k, setK] = useState(0);
  const [rect, setRect] = useState<DOMRect | null>(null);
  const nextBtn = useRef<HTMLButtonElement>(null);
  const close = () => { markSeen(); onClose(); };
  const target = () => steps[k].at.split(",").map((s) => document.querySelector<HTMLElement>(s.trim()))
    .find((e) => e && e.getBoundingClientRect().width > 0);
  useLayoutEffect(() => {
    target()?.scrollIntoView({ block: "nearest" });
    const measure = () => setRect(target()?.getBoundingClientRect() ?? null);
    measure();
    window.addEventListener("resize", measure);
    window.addEventListener("scroll", measure, true);
    return () => { window.removeEventListener("resize", measure); window.removeEventListener("scroll", measure, true); };
  }, [k]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    nextBtn.current?.focus();
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") close(); };
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [k]); // eslint-disable-line react-hooks/exhaustive-deps

  const s = steps[k], last = k === steps.length - 1;
  const vw = window.innerWidth, vh = window.innerHeight, w = Math.min(320, vw - 24);
  // below the control when there is room, above it otherwise; inside it near the top when it fills the screen (the plan)
  const place: React.CSSProperties = !rect ? { top: vh / 2 - 90 } : rect.height > vh * 0.5 ? { top: Math.max(12, rect.top) + 64 }
    : rect.bottom + 200 < vh ? { top: rect.bottom + 12 } : { bottom: vh - rect.top + 12 };
  const left = rect ? Math.min(Math.max(12, rect.left + rect.width / 2 - w / 2), vw - w - 12) : (vw - w) / 2;
  return (
    <>
      {rect && <div className="tour-ring" aria-hidden style={{ top: rect.top - 4, left: rect.left - 4, width: rect.width + 8, height: rect.height + 8 }} />}
      <div className="tour-bubble" role="dialog" aria-labelledby="tour-title" aria-describedby="tour-text" data-testid="tour" style={{ ...place, left, width: w }}>
        <span className="tiny muted">{k + 1} / {steps.length}</span>
        <strong id="tour-title">{s.title[L]}</strong>
        <p id="tour-text" className="small" style={{ margin: 0 }}>{s.text[L]}</p>
        <div className="row" style={{ gap: 6 }}>
          <button className="btn ghost sm" onClick={close}>{B.skip[L]}</button>
          <span className="grow" />
          {k > 0 && <button className="btn sm" onClick={() => setK(k - 1)}>{B.back[L]}</button>}
          <button ref={nextBtn} className="btn primary sm" onClick={() => (last ? close() : setK(k + 1))}>{last ? B.done[L] : B.next[L]}</button>
        </div>
      </div>
    </>
  );
}
