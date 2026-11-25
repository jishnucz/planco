import { fmt, useLang, type Key } from "../i18n";
import type { Derived } from "../types";
import { vastu, type Dir } from "../vastu";

const DIR_KEY: Record<Dir, Key> = { N: "dN", NE: "dNE", E: "dE", SE: "dSE", S: "dS", SW: "dSW", W: "dW", NW: "dNW", C: "dC" };

/** Where the kitchen, bedrooms, toilets, prayer room, stairs and main door sit, read against common Vastu guidance.
 *  Closed by default: optional for families who ask about Vastu, and nothing in the plan is changed. */
export function VastuCard({ derived, northDeg }: { derived: Derived; northDeg: number }) {
  const [, , t] = useLang();
  const r = vastu(derived, northDeg);
  if (!r.items.length) return null;
  const many = new Set(r.items.map((i) => i.floor)).size > 1;
  const dirs = (ds: Dir[]) => ds.map((d) => t(DIR_KEY[d])).join(" / ");
  return (
    <details className="card flat col vastu-card" data-testid="vastu">
      <summary>
        <strong>{fmt(t("vastuTitle"), { g: r.good, n: r.items.length })}</strong>
        {r.avoid > 0 && <span className="chip warn" style={{ marginLeft: 8 }}>{fmt(t("vastuAvoidN"), { n: r.avoid })}</span>}
      </summary>
      <p className="tiny muted" style={{ margin: "6px 0 0" }}>{t("vastuNote")}</p>
      <ul className="vastu-list">
        {r.items.map((i, k) => (
          <li key={k}>
            <span className="grow small">
              <strong>{i.kind === "entrance" ? t("vastuMain") : i.what}</strong>
              {i.kind === "master" && !/master/i.test(i.what) && <span className="muted"> {t("vastuMaster")}</span>}
              {many && <span className="muted"> · {i.floor}</span>}
              <br /><span className="muted">{t(DIR_KEY[i.zone])}</span>
            </span>
            <span className={`chip ${i.verdict === "good" ? "ok" : i.verdict === "avoid" ? "warn" : ""}`}
              title={i.verdict === "good" ? undefined : fmt(t("vastuBest"), { x: dirs(i.best) })}>
              {t(i.verdict === "good" ? "vastuGood" : i.verdict === "avoid" ? "vastuAvoid" : "vastuOk")}
            </span>
            {i.verdict !== "good" && <span className="tiny muted vastu-best">{fmt(t("vastuBest"), { x: dirs(i.best) })}</span>}
          </li>
        ))}
      </ul>
    </details>
  );
}

/** "Vastu 4/6" for a design option card. */
export const vastuShort = (derived: Derived, northDeg: number) => { const r = vastu(derived, northDeg); return r.items.length ? `${r.good}/${r.items.length}` : ""; };
