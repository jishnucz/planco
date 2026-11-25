import { fmt, useLang } from "../i18n";
import { roomSizes } from "../roomsizes";
import type { Derived, Units } from "../types";
import { SQFT_PER_M2 } from "../units";

/** Each room's size against what is usual in real homes of the same size (learned from the ResPlan dataset).
 *  Closed by default, like the Vastu card: a guide only, and nothing in the plan is changed. */
export function RoomSizesCard({ derived, units }: { derived: Derived; units: Units }) {
  const [, , t] = useLang();
  const r = roomSizes(derived);
  if (!r.items.length) return null;
  const usual = r.items.filter((i) => i.verdict === "usual").length;
  const many = new Set(r.items.map((i) => i.floor).filter(Boolean)).size > 1;
  const a = (m2: number) => (units === "ft-in" ? `${Math.round(m2 * SQFT_PER_M2)} sq ft` : `${m2.toFixed(1)} m²`);
  return (
    <details className="card flat col vastu-card" data-testid="room-sizes">
      <summary><strong>{fmt(t("sizesTitle"), { g: usual, n: r.items.length })}</strong></summary>
      <p className="tiny muted" style={{ margin: "6px 0 0" }}>{fmt(t("sizesNote"), { x: a(r.house), b: r.bedrooms })}</p>
      <ul className="vastu-list">
        {r.items.map((i) => (
          <li key={i.id}>
            <span className="grow small">
              <strong>{i.id === "shared" ? t("sizesShared") : i.name}</strong>
              {many && i.floor && <span className="muted"> · {i.floor}</span>}
              <br /><span className="muted">{a(i.area)} · {fmt(t("sizesRange"), { x: `${a(i.lo)} – ${a(i.hi)}` })}</span>
            </span>
            <span className={`chip ${i.verdict === "usual" ? "ok" : i.verdict === "small" ? "warn" : "info"}`}>
              {t(i.verdict === "usual" ? "sizesUsual" : i.verdict === "small" ? "sizesSmall" : "sizesLarge")}
            </span>
          </li>
        ))}
      </ul>
      <p className="tiny muted" style={{ margin: 0 }}><a href="https://github.com/m-agour/ResPlan" target="_blank" rel="noreferrer">{t("sizesSource")}</a></p>
    </details>
  );
}
