import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import type { Model, Pack, Point, RoomType, Side, SurveyResult, Units } from "../types";
import { formatLength, parseLength, SQFT_PER_M2 } from "../units";
import { boundsOf } from "../view";
import { LengthInput } from "./Inspector";

type PlotMode = "rect" | "measured" | "poly";

function isRect(model: Model): boolean {
  const b = model.plot.boundary;
  if (b.length !== 4) return false;
  return new Set(b.map((p) => Math.round(p.x))).size === 2 && new Set(b.map((p) => Math.round(p.y))).size === 2;
}

const uid = () => `RQ-${Math.random().toString(16).slice(2, 10)}`;

function ShapePreview({ pts }: { pts: Point[] }) {
  if (pts.length < 3) return null;
  const [minx, miny, maxx, maxy] = boundsOf(pts.map((p) => [p.x, p.y]));
  const s = Math.min(180 / (maxx - minx || 1), 150 / (maxy - miny || 1));
  const P = (p: Point) => [20 + (p.x - minx) * s, 170 - (p.y - miny) * s];
  return (
    <svg viewBox="0 0 220 190" width={220} height={190} role="img" aria-label="Plot shape preview" style={{ background: "var(--paper)", borderRadius: 8 }}>
      <polygon points={pts.map((p) => P(p).join(",")).join(" ")} fill="var(--accent-tint)" stroke="var(--plot)" strokeWidth={1.5} />
      {pts.map((p, i) => { const [x, y] = P(p); return <text key={i} x={x} y={y} dx={i < 2 ? 0 : 0} dy={i < 2 ? 14 : -5} fontSize={11} fill="var(--ink)" textAnchor="middle">{"ABCD"[i] ?? i}</text>; })}
      <text x={110} y={186} fontSize={9} fill="var(--ink-3)" textAnchor="middle">road along A–B</text>
    </svg>
  );
}

export function SetupDialog({ model, onClose, onSave, busy }: {
  model: Model; busy: boolean; onClose: () => void; onSave: (m: Model, generate: boolean) => Promise<void>;
}) {
  const [d, setD] = useState<Model>(() => structuredClone(model));
  const [packs, setPacks] = useState<Pack[]>([]);
  useEffect(() => { api.jurisdictions().then(setPacks).catch(() => undefined); }, []);
  const pack = packs.find((p) => p.code === d.plot.jurisdiction);
  const units: Units = d.project.display_units;
  const [mode, setMode] = useState<PlotMode>(d.plot.boundary.length === 0 || isRect(d) ? "rect" : "poly");
  const b = d.plot.boundary.length >= 3 ? boundsOf(d.plot.boundary.map((p) => [p.x, p.y])) : null;
  const [width, setWidth] = useState<number | null>(b ? b[2] - b[0] : null);
  const [depth, setDepth] = useState<number | null>(b ? b[3] - b[1] : null);
  const [polyText, setPolyText] = useState(d.plot.boundary.map((p) => `${formatLength(p.x, units)}, ${formatLength(p.y, units)}`).join("\n"));
  const [polyErr, setPolyErr] = useState("");
  const [meas, setMeas] = useState<Record<"ab" | "bc" | "cd" | "da" | "ac" | "bd", number | null>>({ ab: null, bc: null, cd: null, da: null, ac: null, bd: null });
  const [survey, setSurvey] = useState<SurveyResult | null>(null);
  const [surveyErr, setSurveyErr] = useState("");

  const set = (fn: (m: Model) => void) => setD((prev) => { const n = structuredClone(prev); fn(n); return n; });

  const boundary = useMemo<Point[] | null>(() => {
    if (mode === "rect") return width && depth ? [{ x: 0, y: 0 }, { x: width, y: 0 }, { x: width, y: depth }, { x: 0, y: depth }] : null;
    if (mode === "measured") return survey?.points ?? null;
    try {
      const pts = polyText.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => {
        const [x, y] = l.split(/[,;\t]/).map((s) => parseLength(s.trim(), units));
        if (!Number.isFinite(x) || !Number.isFinite(y)) throw new Error(l);
        return { x, y };
      });
      return pts.length >= 3 ? pts : null;
    } catch { return null; }
  }, [mode, width, depth, polyText, units, survey]);

  const area = boundary ? Math.abs(boundary.reduce((s, p, i) => { const q = boundary[(i + 1) % boundary.length]; return s + p.x * q.y - q.x * p.y; }, 0) / 2) : 0;

  const calcSurvey = async () => {
    const { ab, bc, cd, da, ac, bd } = meas;
    if (!ab || !bc || !cd || !da || !ac) { setSurveyErr("Enter all four sides and the diagonal A–C."); return; }
    try { setSurvey(await api.survey({ ab, bc, cd, da, ac, bd })); setSurveyErr(""); }
    catch (e) { setSurvey(null); setSurveyErr((e as Error).message); }
  };

  const save = async (generate: boolean) => {
    if (!boundary) {
      setPolyErr(mode === "poly" ? "Enter one 'x, y' pair per line, at least three points." : mode === "measured" ? "Calculate the plot shape from the measurements first." : "");
      if (mode !== "rect") return;
    }
    setPolyErr("");
    const out = structuredClone(d);
    if (boundary) out.plot.boundary = boundary;
    if (mode === "measured" && boundary) out.plot.road_side = "S"; // side A-B is drawn along the bottom
    await onSave(out, generate);
  };

  const req = d.requirements;
  const sb = d.plot.setbacks;
  const num = (v: string) => (v === "" ? null : Number(v));
  const areaUnit = units === "ft-in" ? "sq ft" : "m²";
  const targetShown = req.target_builtup_m2 == null ? "" : String(Math.round(units === "ft-in" ? req.target_builtup_m2 * SQFT_PER_M2 : req.target_builtup_m2));
  const text = (label: string, value: string, fn: (m: Model, v: string) => void, placeholder = "") => (
    <label className="field">{label}<input className="input" value={value} placeholder={placeholder} onChange={(e) => set((m) => fn(m, e.target.value))} /></label>
  );

  return (
    <div className="modal-back" role="dialog" aria-modal="true" aria-label="Project setup">
      <div className="modal">
        <div className="modal-head"><h2 className="grow">Project setup — site measurements and requirements</h2>
          <button className="btn ghost" onClick={onClose} aria-label="Close">✕</button></div>
        <div className="modal-body">
          {d.project.is_sample_data && <div className="notice info small">This is a fictitious sample project. Replace all values with real, verified project data.</div>}
          {pack && pack.status !== "draft" && <div className="notice small">{pack.name}: {pack.status_note}</div>}

          <section className="col">
            <div className="section-title">Project</div>
            <div className="form-grid">
              {text("Project name", d.project.name, (m, v) => { m.project.name = v; })}
              <label className="field">State / jurisdiction
                <select className="input" value={d.plot.jurisdiction} onChange={(e) => set((m) => { m.plot.jurisdiction = e.target.value; m.plot.local_body_type = "unknown"; })}>
                  {packs.map((p) => <option key={p.code} value={p.code}>{p.name}{p.status === "skeleton" ? " (rules not configured)" : ""}</option>)}
                </select>
              </label>
              <label className="field">Units
                <div className="seg">{(["m", "ft-in"] as Units[]).map((u) => <button key={u} aria-pressed={units === u} onClick={() => set((m) => { m.project.display_units = u; })}>{u === "ft-in" ? "Feet-inches" : "Metres"}</button>)}</div>
              </label>
              <label className="field">Dimension style
                <select className="input" value={d.project.dimension_style} onChange={(e) => set((m) => { m.project.dimension_style = e.target.value as Model["project"]["dimension_style"]; })}>
                  <option value="faces">Wall thickness + clear sizes</option><option value="centreline">Wall centrelines</option>
                </select>
              </label>
              {text("Engineer / designer", d.project.designer_name, (m, v) => { m.project.designer_name = v; })}
              {text("Registration / licence no.", d.project.designer_registration, (m, v) => { m.project.designer_registration = v; })}
            </div>
          </section>

          <section className="col">
            <div className="section-title">Applicant and proposal (title block)</div>
            <div className="form-grid">
              {text("Applicant name", d.project.applicant_name, (m, v) => { m.project.applicant_name = v; })}
              {text("Proposal", d.project.proposal, (m, v) => { m.project.proposal = v; }, "PROPOSED RESIDENTIAL BUILDING")}
            </div>
            <label className="field">Applicant address (one line per row: relation, house name, place, PIN)
              <textarea className="input" rows={3} value={d.project.applicant_address} onChange={(e) => set((m) => { m.project.applicant_address = e.target.value; })} />
            </label>
          </section>

          <section className="col">
            <div className="section-title">Location</div>
            <div className="form-grid">
              <label className="field">Local body type
                <select className="input" value={d.plot.local_body_type} onChange={(e) => set((m) => { m.plot.local_body_type = e.target.value; })}>
                  <option value="unknown">Not specified</option>
                  {pack?.local_bodies.map((lb) => <option key={lb.id} value={lb.id}>{lb.label}</option>)}
                </select>
              </label>
              {text("Local body name", d.plot.local_body_name, (m, v) => { m.plot.local_body_name = v; }, "e.g. name of the Grama Panchayat")}
              {text("Village", d.plot.village, (m, v) => { m.plot.village = v; })}
              {text(pack?.subdivision_label ?? "Taluk", d.plot.taluk, (m, v) => { m.plot.taluk = v; })}
              <label className="field">District
                {pack && pack.districts.length ? (
                  <select className="input" value={d.plot.district} onChange={(e) => set((m) => { m.plot.district = e.target.value; })}>
                    <option value="">Select</option>{pack.districts.map((x) => <option key={x}>{x}</option>)}
                  </select>
                ) : <input className="input" value={d.plot.district} onChange={(e) => set((m) => { m.plot.district = e.target.value; })} />}
              </label>
              {(pack?.parcel_fields ?? [{ key: "survey_number", label: "Survey No.", title_prefix: "" }]).map((pf) =>
                <span key={pf.key}>{text(pf.label, d.plot[pf.key] as string, (m, v) => { (m.plot[pf.key] as string) = v; })}</span>)}
            </div>
          </section>

          <section className="col">
            <div className="row"><div className="section-title grow">Plot measurements</div>
              <div className="seg">{([["rect", "Rectangle"], ["measured", "Measured sides"], ["poly", "Coordinates"]] as [PlotMode, string][]).map(([k, l]) =>
                <button key={k} aria-pressed={mode === k} onClick={() => setMode(k)}>{l}</button>)}</div></div>
            {mode === "rect" && (
              <div className="form-grid">
                <LengthInput label="Width (along X)" value={width} units={units} onCommit={setWidth} />
                <LengthInput label="Depth (along Y)" value={depth} units={units} onCommit={setDepth} />
              </div>
            )}
            {mode === "measured" && (
              <div className="row" style={{ alignItems: "flex-start", flexWrap: "wrap", gap: 16 }}>
                <div className="col grow" style={{ minWidth: 260 }}>
                  <p className="small muted" style={{ margin: 0 }}>Walk the boundary from the road-side corner A, going anticlockwise (A→B along the road). Tape the four sides and the diagonal A–C; the diagonal B–D is an optional check.</p>
                  <div className="form-grid">
                    {([["ab", "A–B (road side)"], ["bc", "B–C"], ["cd", "C–D"], ["da", "D–A"], ["ac", "Diagonal A–C"], ["bd", "Check diagonal B–D (optional)"]] as const).map(([k, l]) => (
                      <LengthInput key={k} label={l} value={meas[k]} units={units} onCommit={(mm) => { setMeas((x) => ({ ...x, [k]: mm })); setSurvey(null); }} />
                    ))}
                  </div>
                  <div className="row"><button className="btn" onClick={() => void calcSurvey()}>Calculate plot shape</button>
                    {survey && <span className="small mono">{survey.area_m2.toFixed(2)} m² · angles {survey.corner_angles_deg.join("°, ")}°</span>}</div>
                  {surveyErr && <div className="notice err small">{surveyErr}</div>}
                  {survey?.warnings.map((w, i) => <div key={i} className="notice small">{w}</div>)}
                  {survey?.check_misclosure_mm != null && !survey.warnings.length && <span className="tiny muted">Check diagonal agrees within {Math.abs(survey.check_misclosure_mm).toFixed(0)} mm.</span>}
                </div>
                {survey && <ShapePreview pts={survey.points} />}
              </div>
            )}
            {mode === "poly" && (
              <label className="field">Boundary corners, one "x, y" per line in order ({units === "ft-in" ? `e.g. 40', 0` : "metres, e.g. 12.2, 0"})
                <textarea className={"input mono" + (polyErr ? " invalid" : "")} rows={5} value={polyText} onChange={(e) => setPolyText(e.target.value)} />
              </label>
            )}
            {polyErr && <span className="tiny" style={{ color: "var(--red)" }}>{polyErr}</span>}
            <div className="small muted">Area from geometry: <span className="mono">{(area / 1e6).toFixed(2)} m² ({(area / 1e6 * SQFT_PER_M2).toFixed(0)} sq ft · {(area / 1e6 / 40.4686).toFixed(2)} cents)</span></div>
            <div className="form-grid">
              <label className="field">Stated plot area (m², from documents)
                <input className="input mono" type="number" min={0} value={d.plot.stated_area_m2 ?? ""} onChange={(e) => set((m) => { m.plot.stated_area_m2 = num(e.target.value); })} />
              </label>
              <label className="field">Road-facing side
                <select className="input" value={mode === "measured" ? "S" : d.plot.road_side ?? ""} disabled={mode === "measured"} onChange={(e) => set((m) => { m.plot.road_side = (e.target.value || null) as Side | null; })}>
                  <option value="">Not specified</option><option value="S">South (bottom)</option><option value="N">North (top)</option><option value="E">East (right)</option><option value="W">West (left)</option>
                </select>
              </label>
              <label className="field">Road width (m)<input className="input mono" type="number" min={0} step={0.1} value={d.plot.road_width_m ?? ""} onChange={(e) => set((m) => { m.plot.road_width_m = num(e.target.value); })} /></label>
              <label className="field">North (° clockwise from sheet up)<input className="input mono" type="number" value={d.plot.north_angle_deg} onChange={(e) => set((m) => { m.plot.north_angle_deg = Number(e.target.value) || 0; })} /></label>
            </div>
            <div className="form-grid">
              {(["N", "E", "S", "W"] as const).map((s) => (
                <label key={s} className="field">Neighbour on {({ N: "north", E: "east", S: "south", W: "west" })[s]} side
                  <input className="input" value={d.plot.neighbours[s] ?? ""} placeholder="PROPERTY OF …" onChange={(e) => set((m) => { m.plot.neighbours[s] = e.target.value; })} /></label>
              ))}
            </div>
          </section>

          <section className="col">
            <div className="section-title">Setbacks (plot boundary to outer face of building)</div>
            <div className="form-grid">
              {(["front", "rear", "left", "right"] as const).map((k) => (
                <LengthInput key={k} label={k[0].toUpperCase() + k.slice(1) + (k === "left" || k === "right" ? " (facing the plot from the road)" : "")}
                  value={sb[k]} units={units} onCommit={(mm) => set((m) => { m.plot.setbacks[k] = mm; })} />
              ))}
            </div>
            <label className="check"><input type="checkbox" checked={sb.verified} onChange={(e) => set((m) => { m.plot.setbacks.verified = e.target.checked; })} />
              I have verified these setbacks against the applicable rules and site conditions</label>
            {text("Source of setback values", sb.source, (m, v) => { m.plot.setbacks.source = v; }, "e.g. checked against KPBR 2019 by …")}
          </section>

          <section className="col">
            <div className="section-title">Building requirements</div>
            <div className="form-grid">
              {([["bedrooms", "Bedrooms"], ["attached_baths", "Attached toilets"], ["common_baths", "Common toilets"], ["floors", "Floors"]] as const).map(([k, l]) => (
                <label key={k} className="field">{l}<input className="input mono" type="number" min={k === "floors" ? 1 : 0} max={k === "floors" ? 4 : 8} value={req[k]}
                  onChange={(e) => set((m) => { m.requirements[k] = Math.max(0, Math.round(Number(e.target.value) || 0)); })} /></label>
              ))}
              <label className="field">Target built-up ({areaUnit})<input className="input mono" type="number" min={0} value={targetShown}
                onChange={(e) => set((m) => { const v = num(e.target.value); m.requirements.target_builtup_m2 = v == null ? null : units === "ft-in" ? v / SQFT_PER_M2 : v; })} /></label>
              <label className="field">Approx. budget (₹, reference only)<input className="input mono" type="number" min={0} value={req.budget_inr ?? ""} onChange={(e) => set((m) => { m.requirements.budget_inr = num(e.target.value); })} /></label>
              {text("Roof type (for the area table)", d.building.roof_type, (m, v) => { m.building.roof_type = v; }, "e.g. RCC flat roof / Sheet roof")}
            </div>
            <div className="row" style={{ flexWrap: "wrap", gap: 14 }}>
              {([["living", "Living"], ["dining", "Dining"], ["kitchen", "Kitchen"], ["work_area", "Work area"], ["sitout", "Sit-out"], ["staircase", "Staircase"],
                ["car_porch", "Car porch"], ["store", "Store"], ["staircase_near_entrance", "Staircase near entrance"]] as const).map(([k, l]) => (
                <label key={k} className="check"><input type="checkbox" checked={req[k]} onChange={(e) => set((m) => { m.requirements[k] = e.target.checked; })} />{l}</label>
              ))}
            </div>
            <div className="card flat col">
              <div className="row"><div className="section-title grow" style={{ margin: 0 }}>Required room sizes (clear, become locked)</div>
                <button className="btn sm" onClick={() => set((m) => { m.requirements.room_requests.push({ id: uid(), type: "bedroom", name: "", clear_width: null, clear_depth: null, attached_bath: false }); })}>Add room size</button></div>
              {req.room_requests.length === 0 && <span className="small muted">None — the generator uses drafting defaults, which you must review.</span>}
              {req.room_requests.map((rq, i) => (
                <div key={rq.id} className="row" style={{ alignItems: "flex-end", flexWrap: "wrap" }}>
                  <label className="field" style={{ width: 130 }}>Type
                    <select className="input" value={rq.type} onChange={(e) => set((m) => { m.requirements.room_requests[i].type = e.target.value as RoomType; })}>
                      {["bedroom", "living", "dining", "kitchen", "work_area", "bath", "staircase", "sitout", "study", "prayer", "store", "other"].map((t) => <option key={t} value={t}>{t.replace("_", " ")}</option>)}
                    </select></label>
                  <label className="field" style={{ width: 150 }}>Name<input className="input" value={rq.name} placeholder="Master Bedroom" onChange={(e) => set((m) => { m.requirements.room_requests[i].name = e.target.value; })} /></label>
                  <div style={{ width: 120 }}><LengthInput label="Width (frontage)" value={rq.clear_width} units={units} onCommit={(mm) => set((m) => { m.requirements.room_requests[i].clear_width = mm; })} /></div>
                  <div style={{ width: 120 }}><LengthInput label="Depth" value={rq.clear_depth} units={units} onCommit={(mm) => set((m) => { m.requirements.room_requests[i].clear_depth = mm; })} /></div>
                  <button className="btn sm danger" onClick={() => set((m) => { m.requirements.room_requests.splice(i, 1); })}>Remove</button>
                </div>
              ))}
            </div>
            <label className="field">Preferences and notes (recorded with the project; use the assistant to act on them)
              <textarea className="input" rows={2} value={req.preferences.join("\n")} onChange={(e) => set((m) => { m.requirements.preferences = e.target.value.split("\n").filter((x) => x.trim()); })} />
            </label>
          </section>
        </div>
        <div className="modal-foot">
          <button className="btn" onClick={onClose}>Cancel</button>
          <button className="btn" disabled={busy} onClick={() => void save(false)}>Save</button>
          <button className="btn primary" disabled={busy} onClick={() => void save(true)}>Save and generate options</button>
        </div>
      </div>
    </div>
  );
}
