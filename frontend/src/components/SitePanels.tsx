import { useEffect, useState } from "react";
import { api, downloadArtifact } from "../api";
import type { Model, ProjectPayload, Quantities, Side, Units } from "../types";
import { formatLength } from "../units";
import { boundsOf } from "../view";
import { LengthInput } from "./Inspector";
import { MapCard } from "./MapCard";

type Ops = (ops: Record<string, unknown>[], label: string) => Promise<boolean>;
const SIDES: Side[] = ["N", "E", "S", "W"];
const SIDE_NAME: Record<Side, string> = { N: "North", E: "East", S: "South", W: "West" };
const SOURCE: Record<string, string> = { user_entered: "entered by user", site_measured: "site measured", survey_document: "from survey document", verified_survey: "verified survey" };

export function SitePanel({ data, busy, onOps, onPayload, flash }: {
  data: ProjectPayload; busy: boolean; onOps: Ops; onPayload: (p: ProjectPayload) => void; flash: (t: string, err?: boolean) => void;
}) {
  const model = data.model;
  const units: Units = model.project.display_units;
  const roads = data.analysis.derived.site.roads;
  const [side, setSide] = useState<Side>("E");
  const [width, setWidth] = useState<number | null>(null);
  const [gateSide, setGateSide] = useState<Side>(model.plot.road_side ?? "S");
  const [moveSide, setMoveSide] = useState<Side>("S");
  const [dist, setDist] = useState<number | null>(null);
  const b = model.plot.boundary.length >= 3 ? boundsOf(model.plot.boundary.map((p) => [p.x, p.y])) : null;
  const meas = data.analysis.derived.plot.setbacks_measured.sheet ?? {};

  return (
    <div className="col" style={{ gap: 12 }}>
      <div className="notice small">Site information here is what you have entered. Drawing or changing a road does not change the real road or
        establish a legal boundary; confirm against the survey and records.</div>
      <div className="card flat col">
        <div className="section-title">Plot</div>
        <div className="small">Boundary source: <strong>{SOURCE[model.plot.boundary_source] ?? model.plot.boundary_source}</strong></div>
        {b && <div className="small mono">{formatLength(b[2] - b[0], units)} (X) x {formatLength(b[3] - b[1], units)} (Y) · {(data.analysis.derived.plot.area / 1e6).toFixed(2)} m²</div>}
        {b && model.plot.boundary.length === 4 && (
          <div className="row">
            <LengthInput label="Plot size X" value={b[2] - b[0]} units={units} disabled={busy} onCommit={(mm) => mm && void onOps([{ op: "set_plot_size", size_x: mm }], "Plot size")} />
            <LengthInput label="Plot size Y" value={b[3] - b[1]} units={units} disabled={busy} onCommit={(mm) => mm && void onOps([{ op: "set_plot_size", size_y: mm }], "Plot size")} />
          </div>
        )}
      </div>
      <div className="card flat col">
        <div className="section-title">Roads</div>
        {roads.length === 0 && <span className="small muted">No road recorded.</span>}
        {roads.map((r) => (
          <div key={r.id} className="row" style={{ flexWrap: "wrap" }}>
            <strong className="small" style={{ width: 70 }}>{SIDE_NAME[r.side]}</strong>
            <div style={{ width: 110 }}><LengthInput label="Width" value={r.width} units="m" disabled={busy}
              onCommit={(mm) => mm && void onOps([{ op: "update_road", road_id: r.id === "RD-primary" ? null : r.id, width: mm }], "Road width")} /></div>
            {r.primary ? <span className="chip info">primary (front)</span> :
              <button className="btn sm" disabled={busy} onClick={() => void onOps([{ op: "update_road", road_id: r.id, primary: true }], "Primary road")}>Make primary</button>}
            {r.id !== "RD-primary" && <button className="btn sm danger" disabled={busy} onClick={() => void onOps([{ op: "delete_road", road_id: r.id }], "Delete road")}>Delete</button>}
            <span className="tiny muted">{SOURCE[r.source] ?? r.source}</span>
          </div>
        ))}
        <div className="row" style={{ alignItems: "flex-end" }}>
          <label className="field" style={{ width: 100 }}>Side<select className="input" value={side} onChange={(e) => setSide(e.target.value as Side)}>
            {SIDES.map((s) => <option key={s} value={s}>{SIDE_NAME[s]}</option>)}</select></label>
          <div style={{ width: 110 }}><LengthInput label="Width (m)" value={width} units="m" onCommit={setWidth} /></div>
          <button className="btn" disabled={busy || !width} onClick={() => void onOps([{ op: "add_road", side, width }], "Add road")}>Add road</button>
        </div>
        <p className="tiny muted">The primary road defines the front: front, rear and side setbacks are measured relative to it.</p>
      </div>
      <div className="card flat col">
        <div className="section-title">Access</div>
        {model.plot.access_points.map((ap) => (
          <div key={ap.id} className="row small"><span className="grow">{ap.kind} on {SIDE_NAME[ap.side]} boundary, {(ap.width / 1000).toFixed(2)} m</span>
            <button className="btn sm danger" disabled={busy} onClick={() => void onOps([{ op: "delete_entity", entity_id: ap.id }], "Delete access")}>Delete</button></div>
        ))}
        <div className="row">
          <select className="input" style={{ width: 110 }} aria-label="Gate side" value={gateSide} onChange={(e) => setGateSide(e.target.value as Side)}>
            {SIDES.map((s) => <option key={s} value={s}>{SIDE_NAME[s]}</option>)}</select>
          <button className="btn" disabled={busy} onClick={() => void onOps([{ op: "add_access_point", side: gateSide, width: 3000, kind: "gate" }], "Add gate")}>Add 3 m gate (centred)</button>
        </div>
      </div>
      <div className="card flat col">
        <div className="section-title">Building position</div>
        <div className="small">Measured distance from the building's outer face: {SIDES.filter((s) => meas[s] != null).map((s) => `${SIDE_NAME[s]} ${formatLength(meas[s], units)}`).join(" · ")}</div>
        <div className="row" style={{ alignItems: "flex-end" }}>
          <label className="field" style={{ width: 100 }}>Boundary<select className="input" value={moveSide} onChange={(e) => setMoveSide(e.target.value as Side)}>
            {SIDES.map((s) => <option key={s} value={s}>{SIDE_NAME[s]}</option>)}</select></label>
          <div style={{ width: 120 }}><LengthInput label="Distance" value={dist} units={units} onCommit={setDist} /></div>
          <button className="btn" disabled={busy || dist == null} onClick={() => void onOps([{ op: "set_boundary_distance", side: moveSide, distance: dist }], "Move building")}>Set distance</button>
        </div>
      </div>
      <MapCard model={model} busy={busy} onSave={async (m) => { try { onPayload(await api.saveModel(data.id, m, data.revision, "plot.location")); } catch (e) { flash((e as Error).message, true); } }} />
      <ReferencesCard data={data} busy={busy} onPayload={onPayload} flash={flash} />
    </div>
  );
}

function ReferencesCard({ data, busy, onPayload, flash }: { data: ProjectPayload; busy: boolean; onPayload: (p: ProjectPayload) => void; flash: (t: string, err?: boolean) => void }) {
  const [info, setInfo] = useState<Record<string, unknown> | null>(null);
  const [metres, setMetres] = useState(false);
  const [find, setFind] = useState("");
  const [replace, setReplace] = useState("");
  const upload = async (file: File) => {
    const buf = new Uint8Array(await file.arrayBuffer());
    let bin = "";
    for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode(...buf.subarray(i, i + 0x8000));
    try {
      const res = await api.importReference(data.id, file.name, btoa(bin), metres ? 1000 : undefined);
      onPayload(res);
      setInfo(res.import);
      flash(`Imported ${file.name} as a reference underlay (the original file is kept unchanged).`);
    } catch (e) { flash((e as Error).message, true); }
  };
  return (
    <div className="card flat col">
      <div className="section-title">Existing drawings (DXF import)</div>
      <p className="tiny muted" style={{ margin: 0 }}>Imported DXF files are kept unchanged and shown as a true-scale underlay for tracing. "Make editable rooms"
        finds the enclosed spaces between wall lines and their room names (no AI); check every room against the original. Text edits are made on a copy.</p>
      <label className="check small"><input type="checkbox" checked={metres} onChange={(e) => setMetres(e.target.checked)} />File is drawn in metres (overrides its declared units)</label>
      <input type="file" accept=".dxf" aria-label="Import DXF" disabled={busy} onChange={(e) => { const f = e.target.files?.[0]; if (f) void upload(f); e.target.value = ""; }} />
      {info && <div className="tiny mono">{String(info.units_note || "")} Entities: {JSON.stringify(info.entity_counts)}</div>}
      {data.model.references.map((r) => (
        <div key={r.id} className="col" style={{ gap: 4, borderTop: "1px solid var(--line)", paddingTop: 6 }}>
          <div className="row small"><strong className="grow">{r.filename}</strong>
            <label className="check"><input type="checkbox" checked={r.visible} disabled={busy}
              onChange={async (e) => onPayload(await api.updateReference(data.id, r.id, data.revision, { visible: e.target.checked }))} />show</label>
            <button className="btn sm danger" disabled={busy} onClick={async () => onPayload(await api.updateReference(data.id, r.id, data.revision, { remove: true }))}>Remove</button></div>
          <button className="btn sm" disabled={busy} onClick={async () => {
            try {
              const pv = await api.referenceRooms(data.id, r.id, data.revision, false);
              if (!pv.report.rooms.length) { flash(pv.report.notes.join(" "), true); return; }
              const list = pv.report.rooms.map((x) => `${x.name || "(no name)"}: ${(x.clear_mm[0] / 1000).toFixed(2)} x ${(x.clear_mm[1] / 1000).toFixed(2)} m${x.size_text ? ` (drawing says ${x.size_text})` : ""}`).join("\n");
              if (!window.confirm(`${pv.report.notes.join("\n")}\n\n${list}\n\nReplace the ground floor rooms with these? (Undo is available.)`)) return;
              const res = await api.referenceRooms(data.id, r.id, data.revision, true);
              onPayload(res as ProjectPayload);
              flash(`${pv.report.rooms.length} rooms created from ${r.filename}. Check them against the drawing.`);
            } catch (e) { flash((e as Error).message, true); }
          }}>Make editable rooms from this drawing</button>
          <div className="row">
            <input className="input small" placeholder="Find text" value={find} onChange={(e) => setFind(e.target.value)} />
            <input className="input small" placeholder="Replace with" value={replace} onChange={(e) => setReplace(e.target.value)} />
            <button className="btn sm" disabled={!find || busy} onClick={async () => {
              try {
                const art = await api.editReferenceCopy(data.id, r.id, [{ type: "replace_text", find, replace }]);
                const n = (art.meta.edits as { entities_changed: number }[])[0]?.entities_changed ?? 0;
                flash(`Edited copy saved (${n} text entities changed; original unchanged: ${String(art.meta.original_unchanged)}).`);
                await downloadArtifact(art);
              } catch (e) { flash((e as Error).message, true); }
            }}>Edit copy</button>
          </div>
        </div>
      ))}
    </div>
  );
}

export function QuantitiesPanel({ data, busy, onSaveModel, flash }: {
  data: ProjectPayload; busy: boolean; onSaveModel: (m: Model, label: string) => Promise<unknown>; flash: (t: string, err?: boolean) => void;
}) {
  const [q, setQ] = useState<Quantities | null>(null);
  useEffect(() => { api.quantities(data.id).then(setQ).catch((e) => flash(e.message, true)); }, [data.id, data.revision]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!q) return <div className="thinking"><i /><i /><i /> Calculating</div>;
  const est = data.model.building.estimate;
  const setEst = (k: keyof typeof est, v: number | null) => { const m = structuredClone(data.model); (m.building.estimate[k] as number | null) = v; void onSaveModel(m, "Estimate settings"); };
  const cats = [...new Set(q.items.map((i) => i.category))];
  return (
    <div className="col" style={{ gap: 12 }}>
      <div className="notice small">{q.disclaimer}</div>
      <div className="row"><button className="btn" disabled={busy} onClick={async () => {
        try { await downloadArtifact(await api.exportFile(data.id, "csv")); } catch (e) { flash((e as Error).message, true); }
      }}>Export CSV</button><span className="tiny muted">Updates automatically after every edit (revision {data.revision}).</span></div>
      {cats.map((c) => (
        <div key={c} className="card flat col" style={{ gap: 4 }}>
          <div className="section-title">{c}</div>
          {q.items.filter((i) => i.category === c).map((i) => (
            <details key={i.id}>
              <summary className="row small" style={{ cursor: "pointer" }}><span className="grow">{i.description}</span><strong className="mono">{i.quantity} {i.unit}</strong></summary>
              <div className="tiny muted">Method: {i.method}{i.includes ? ` · Includes: ${i.includes}` : ""}{i.excludes ? ` · Excludes: ${i.excludes}` : ""}{i.allowance ? ` · Allowance: ${i.allowance}` : ""}</div>
            </details>
          ))}
        </div>
      ))}
      <div className="tiny muted">{q.concrete_note}</div>
      <div className="card flat col">
        <div className="section-title">Assumptions (editable)</div>
        <div className="form-grid">
          <label className="field">Floor tile waste %<input className="input mono" type="number" min={0} max={30} defaultValue={est.floor_tile_waste_pct} disabled={busy} onBlur={(e) => Number(e.target.value) !== est.floor_tile_waste_pct && setEst("floor_tile_waste_pct", Number(e.target.value))} /></label>
          <label className="field">Wall tile waste %<input className="input mono" type="number" min={0} max={30} defaultValue={est.wall_tile_waste_pct} disabled={busy} onBlur={(e) => Number(e.target.value) !== est.wall_tile_waste_pct && setEst("wall_tile_waste_pct", Number(e.target.value))} /></label>
          <label className="field">Paint coats<input className="input mono" type="number" min={1} max={5} defaultValue={est.paint_coats} disabled={busy} onBlur={(e) => Number(e.target.value) !== est.paint_coats && setEst("paint_coats", Number(e.target.value))} /></label>
          <label className="field">Toilet dado (mm)<input className="input mono" type="number" min={0} defaultValue={est.bath_dado_height} disabled={busy} onBlur={(e) => Number(e.target.value) !== est.bath_dado_height && setEst("bath_dado_height", Number(e.target.value))} /></label>
          <label className="field">Roof slab thickness (mm, enables concrete)<input className="input mono" type="number" min={0} defaultValue={data.model.building.roof.slab_thickness ?? ""} disabled={busy}
            onBlur={(e) => { const v = e.target.value === "" ? null : Number(e.target.value); if (v !== data.model.building.roof.slab_thickness) { const m = structuredClone(data.model); m.building.roof.slab_thickness = v; void onSaveModel(m, "Roof slab thickness"); } }} /></label>
        </div>
      </div>
      <div className="card flat col">
        <div className="section-title">Rooms</div>
        <table className="data"><thead><tr><th>Room</th><th>Clear</th><th>Floor m²</th><th>Paint m²</th></tr></thead><tbody>
          {q.rooms.map((r, i) => <tr key={i}><td>{r.room}</td><td className="mono tiny">{(r.clear_width_mm / 1000).toFixed(2)} x {(r.clear_depth_mm / 1000).toFixed(2)}</td>
            <td className="mono">{r.floor_area_m2}</td><td className="mono">{r.paint_m2}</td></tr>)}
        </tbody></table>
      </div>
      <div className="card flat col">
        <div className="section-title">Door / window schedule</div>
        <table className="data"><thead><tr><th>Mark</th><th>Type</th><th>W x H (mm)</th><th>Nos</th></tr></thead><tbody>
          {q.schedule.map((s) => <tr key={s.mark}><td>{s.mark}</td><td>{s.type}</td><td className="mono tiny">{Math.round(s.width_mm)} x {Math.round(s.height_mm)}</td><td>{s.count}</td></tr>)}
        </tbody></table>
      </div>
    </div>
  );
}
