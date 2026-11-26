import { useEffect, useState } from "react";
import { api } from "../api";
import { useLang } from "../i18n";
import type { Derived, Model } from "../types";
import { formatArea } from "../units";
import { FLOOR_ML } from "./Gallery";
import { DEFAULT_LOOK, House3D } from "./House3D";
import { GuestSettings } from "./Landing";
import { PlanThumbnail } from "./PlanDrawing";

const W = {
  loading: ["Opening the plan…", "പ്ലാൻ തുറക്കുന്നു…"],
  shared: ["A house plan shared with you from PlanCo. You can look at it; only its owner can change it.",
    "PlanCo-ൽ നിന്ന് നിങ്ങളുമായി പങ്കുവെച്ച വീടിന്റെ പ്ലാൻ. കാണാൻ മാത്രം; മാറ്റം വരുത്താൻ ഉടമയ്ക്കേ കഴിയൂ."],
  plan: ["Plan", "പ്ലാൻ"],
  threeD: ["3D", "3D"],
  builtup: ["Built-up area", "നിർമ്മിത വിസ്തീർണ്ണം"],
  bedrooms: ["Bedrooms", "കിടപ്പുമുറികൾ"],
  floors: ["Floors", "നിലകൾ"],
  note: ["Drawings from PlanCo are drafts. The registered engineer's signed drawing is what gets built.",
    "PlanCo-ലെ ഡ്രോയിംഗുകൾ കരടുകളാണ്. രജിസ്റ്റർ ചെയ്ത എഞ്ചിനീയർ ഒപ്പിട്ട ഡ്രോയിംഗ് അനുസരിച്ചാണ് പണിയേണ്ടത്."],
  commentTitle: ["Tell the designer what to change", "എന്ത് മാറ്റണമെന്ന് ഡിസൈനറോട് പറയൂ"],
  commentName: ["Your name", "നിങ്ങളുടെ പേര്"],
  commentText: ["Your comment (for example: kitchen a little bigger)", "നിങ്ങളുടെ അഭിപ്രായം (ഉദാ: അടുക്കള കുറച്ചുകൂടി വലുതാക്കണം)"],
  commentSend: ["Send", "അയയ്ക്കുക"],
  commentSent: ["Sent. The designer will see your comment.", "അയച്ചു. ഡിസൈനർ നിങ്ങളുടെ അഭിപ്രായം കാണും."],
  commentPrivacy: ["Only the person who shared this plan sees your name and comment.", "ഈ പ്ലാൻ പങ്കുവെച്ച ആൾക്ക് മാത്രമേ നിങ്ങളുടെ പേരും അഭിപ്രായവും കാണാൻ കഴിയൂ."],
  cta: ["Make a plan for your own plot", "നിങ്ങളുടെ പ്ലോട്ടിന് ഒരു പ്ലാൻ ഉണ്ടാക്കൂ"],
} as const;

/** A client's comment to the plan's owner (no sign-in). */
function CommentForm({ token, w }: { token: string; w: (k: keyof typeof W) => string }) {
  const [name, setName] = useState("");
  const [text, setText] = useState("");
  const [state, setState] = useState<"" | "busy" | "sent">("");
  const [err, setErr] = useState("");
  return (
    <form className="card flat col shared-comment" style={{ gap: 8 }} data-testid="shared-comment" onSubmit={async (e) => {
      e.preventDefault();
      setState("busy"); setErr("");
      try { await api.commentShared(token, name, text); setText(""); setState("sent"); } catch (x) { setErr((x as Error).message); setState(""); }
    }}>
      <strong>{w("commentTitle")}</strong>
      <label className="field small">{w("commentName")}<input className="input" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} /></label>
      <label className="field small">{w("commentText")}<textarea className="input" rows={3} value={text} maxLength={1000} required onChange={(e) => { setText(e.target.value); setState(""); }} /></label>
      <div className="row" style={{ gap: 8 }}>
        <button className="btn primary" type="submit" disabled={state === "busy" || !text.trim()}>{w("commentSend")}</button>
        {state === "sent" && <span className="small" role="status">{w("commentSent")}</span>}
        {err && <span className="small" role="alert" style={{ color: "var(--red)" }}>{err}</span>}
      </div>
      <p className="tiny muted" style={{ margin: 0 }}>{w("commentPrivacy")}</p>
    </form>
  );
}

/** #/s/<token>: a plan its owner shared with a link. Read only, no sign-in; personal details are removed by the server. */
export function SharedPlan({ token }: { token: string }) {
  const [lang, , t] = useLang();
  const w = (k: keyof typeof W) => W[k][lang === "ml" ? 1 : 0];
  const [data, setData] = useState<{ name: string; model: Model; derived: Derived } | null>(null);
  const [err, setErr] = useState("");
  const [view, setView] = useState<"plan" | "3d">("plan");
  useEffect(() => { api.shared(token).then(setData).catch((e) => setErr((e as Error).message)); }, [token]);
  const d = data?.derived;
  const beds = d ? d.floors.flatMap((f) => f.rooms).filter((r) => r.type === "bedroom").length : 0;
  return (
    <div className="brand legal-page shared-plan">
      <header className="land-nav"><div className="land-nav-in">
        <a className="land-logo" href="#/"><span className="brand-badge" aria-hidden>P</span><span className="land-logo-text">{t("appName")}</span></a>
        <div className="land-auth"><GuestSettings /></div>
      </div></header>
      <main className="shared-main">
        {err ? <div className="notice err" role="alert">{err}</div> : !data || !d ? <p className="muted">{w("loading")}</p> : <>
          <h1 className="brand-h2">{data.name}</h1>
          <p className="muted" style={{ margin: 0 }}>{w("shared")}</p>
          <dl className="shared-facts">
            <div><dt>{w("builtup")}</dt><dd>{formatArea(d.totals.builtup, data.model.project.display_units)}</dd></div>
            <div><dt>{w("bedrooms")}</dt><dd>{beds}</dd></div>
            <div><dt>{w("floors")}</dt><dd>{d.floors.length}</dd></div>
          </dl>
          <div className="seg" role="group" aria-label={w("plan") + " / 3D"}>
            <button aria-pressed={view === "plan"} onClick={() => setView("plan")}>{w("plan")}</button>
            <button aria-pressed={view === "3d"} onClick={() => setView("3d")}>{w("threeD")}</button>
          </div>
          {view === "plan" ? (
            <div className="shared-floors">
              {d.floors.map((f, i) => {
                const name = data.model.building.floors[i]?.name ?? "";
                return (
                  <figure key={f.floor_id} className="card flat">
                    <PlanThumbnail floor={f} plot={d.plot.boundary} width={900} height={640} />
                    <figcaption className="small muted">{lang === "ml" ? FLOOR_ML[name] ?? name : name}</figcaption>
                  </figure>
                );
              })}
            </div>
          ) : <div className="shared-3d"><House3D model={data.model} derived={d} look={DEFAULT_LOOK} /></div>}
          <CommentForm token={token} w={w} />
          <p className="tiny muted" style={{ margin: 0 }}>{w("note")}</p>
          <a className="btn primary" href="#/register">{w("cta")}</a>
        </>}
      </main>
    </div>
  );
}
