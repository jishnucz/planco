import { useState } from "react";
import { api } from "../api";
import type { Key } from "../i18n";

const LETTERS = "ABCDEFGHIJ";
export interface ShapeResult {
  points: { x: number; y: number }[]; area_m2: number; area_cents: number; corner_angles_deg: number[]; is_rectangle: boolean; warnings: string[];
}

function num(v: string): number | null {
  const n = parseFloat(v);
  return Number.isFinite(n) && n > 0 ? n : null;
}

/** Plot from measured sides plus diagonals from corner A (any shape with 3 to 8 corners). Side A-B runs along the road. */
export function MeasuredPlot({ unitMm, unitLabel, t, onUse }: {
  unitMm: number; unitLabel: string; t: (k: Key) => string; onUse: (r: ShapeResult) => void;
}) {
  const [n, setN] = useState(4);
  const [sides, setSides] = useState<string[]>(Array(10).fill(""));
  const [diags, setDiags] = useState<string[]>(Array(8).fill(""));
  const [check, setCheck] = useState("");
  const [inward, setInward] = useState<number[]>([]);
  const [res, setRes] = useState<ShapeResult | null>(null);
  const [err, setErr] = useState("");
  const L = (i: number) => LETTERS[i % n];
  const run = async () => {
    setErr(""); setRes(null);
    const s = sides.slice(0, n).map(num), d = diags.slice(0, Math.max(n - 3, 0)).map(num);
    if (s.some((x) => x == null) || d.some((x) => x == null)) { setErr(t("fillAll")); return; }
    try {
      const checks: Record<string, number> = {};
      if (n >= 4 && num(check)) checks["BD"] = num(check)! * unitMm;
      setRes(await api.surveyPolygon(s.map((x) => x! * unitMm), d.map((x) => x! * unitMm), inward, checks));
    } catch (e) { setErr((e as Error).message); }
  };
  return (
    <div className="col" style={{ gap: 8 }}>
      <p className="tiny muted" style={{ margin: 0 }}>{t("measuredHelp")}</p>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <span>{t("corners")}</span>
        <div className="row" style={{ gap: 4 }}>
          <button className="btn icon" aria-label="Fewer corners" disabled={n <= 3} onClick={() => { setN(n - 1); setRes(null); }}>−</button>
          <strong className="mono" style={{ width: 28, textAlign: "center" }}>{n}</strong>
          <button className="btn icon" aria-label="More corners" disabled={n >= 8} onClick={() => { setN(n + 1); setRes(null); }}>+</button>
        </div>
      </div>
      <div className="form-grid">
        {Array.from({ length: n }, (_, i) => (
          <label key={"s" + i} className="field">{t("side")} {L(i)}-{L(i + 1)}{i === 0 ? ` (${t("alongRoad")})` : ""} ({unitLabel})
            <input className="input easy-input" inputMode="decimal" value={sides[i]} onChange={(e) => { const v = [...sides]; v[i] = e.target.value; setSides(v); }} /></label>
        ))}
        {Array.from({ length: Math.max(n - 3, 0) }, (_, i) => (
          <label key={"d" + i} className="field">{t("diagonal")} A-{L(i + 2)} ({unitLabel})
            <input className="input easy-input" inputMode="decimal" value={diags[i]} onChange={(e) => { const v = [...diags]; v[i] = e.target.value; setDiags(v); }} /></label>
        ))}
        {n >= 4 && (
          <label className="field">{t("diagonal")} B-D ({t("optionalCheck")})
            <input className="input easy-input" inputMode="decimal" value={check} onChange={(e) => setCheck(e.target.value)} /></label>
        )}
      </div>
      {n >= 4 && (
        <details className="small"><summary>{t("inwardCorners")}</summary>
          <div className="row" style={{ flexWrap: "wrap", gap: 10 }}>
            {Array.from({ length: n - 2 }, (_, i) => i + 2).map((c) => (
              <label key={c} className="check"><input type="checkbox" checked={inward.includes(c)}
                onChange={(e) => setInward(e.target.checked ? [...inward, c] : inward.filter((x) => x !== c))} />{L(c)}</label>
            ))}
          </div>
        </details>
      )}
      <button className="btn" onClick={() => void run()}>{t("checkShape")}</button>
      {err && <div className="notice small err">{err}</div>}
      {res && (
        <div className="card flat col" style={{ gap: 6 }}>
          <ShapePreview points={res.points} unitMm={unitMm} unitLabel={unitLabel} />
          <div className="small">{res.area_m2.toFixed(1)} m² · {(res.area_m2 * 10.7639).toFixed(0)} sq ft · {res.area_cents.toFixed(2)} cents
            {res.is_rectangle ? ` · ${t("rectangle")}` : ""}</div>
          {res.warnings.map((w) => <div key={w} className="notice small">{w}</div>)}
          <button className="btn primary easy-big" onClick={() => onUse(res)}>{t("useShape")}</button>
        </div>
      )}
    </div>
  );
}

export function ShapePreview({ points, unitMm, unitLabel }: { points: { x: number; y: number }[]; unitMm: number; unitLabel: string }) {
  const xs = points.map((p) => p.x), ys = points.map((p) => p.y);
  const minx = Math.min(...xs), maxx = Math.max(...xs), miny = Math.min(...ys), maxy = Math.max(...ys);
  const W = 300, H = 200, pad = 28;
  const s = Math.min((W - 2 * pad) / (maxx - minx || 1), (H - 2 * pad) / (maxy - miny || 1));
  const P = (p: { x: number; y: number }): [number, number] => [pad + (p.x - minx) * s, H - pad - (p.y - miny) * s];
  const n = points.length;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Plot shape" style={{ width: "100%", maxWidth: 360, background: "var(--paper)", borderRadius: 8 }}>
      <polygon points={points.map((p) => P(p).join(",")).join(" ")} fill="var(--accent-tint)" stroke="var(--accent)" strokeWidth={2} />
      <line x1={P(points[0])[0]} y1={P(points[0])[1] + 10} x2={P(points[1])[0]} y2={P(points[1])[1] + 10} stroke="var(--ink-3)" strokeDasharray="4 3" />
      {points.map((p, i) => {
        const [x, y] = P(p);
        const q = points[(i + 1) % n];
        const [x2, y2] = P(q);
        const len = Math.hypot(q.x - p.x, q.y - p.y) / unitMm;
        return (
          <g key={i}>
            <circle cx={x} cy={y} r={3} fill="var(--ink)" />
            <text x={x} y={y} dx={-10} dy={-6} fontSize={12} fontWeight={700} fill="var(--ink)">{LETTERS[i]}</text>
            <text x={(x + x2) / 2} y={(y + y2) / 2} dy={-3} fontSize={10} textAnchor="middle" fill="var(--ink-2)">{len.toFixed(1)} {unitLabel}</text>
          </g>
        );
      })}
      <text x={W / 2} y={H - 4} fontSize={10} textAnchor="middle" fill="var(--ink-3)">road</text>
    </svg>
  );
}
