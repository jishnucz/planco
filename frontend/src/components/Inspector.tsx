import { useEffect, useState } from "react";
import type { DerivedFloor, Floor, Model, Units } from "../types";
import { ROOM_TYPES } from "../types";
import { formatArea, formatLength, parseLength } from "../units";
import type { Selection } from "./CadCanvas";

type Ops = (ops: Record<string, unknown>[], label: string) => void;

export function LengthInput({ value, units, onCommit, label, disabled }: {
  value: number | null; units: Units; onCommit: (mm: number | null) => void; label: string; disabled?: boolean;
}) {
  const fmt = (v: number | null) => (v == null ? "" : units === "ft-in" ? formatLength(v, units) : (v / 1000).toString());
  const [text, setText] = useState(fmt(value));
  const [bad, setBad] = useState(false);
  useEffect(() => { setText(fmt(value)); setBad(false); }, [value, units]); // eslint-disable-line react-hooks/exhaustive-deps
  const commit = () => {
    if (text.trim() === "") { setBad(false); onCommit(null); return; }
    try {
      const mm = parseLength(text, units);
      setBad(false);
      if (value == null || Math.abs(mm - value) > 0.5) onCommit(mm);
    } catch { setBad(true); }
  };
  return (
    <label className="field">
      {label}
      <input className={"input mono" + (bad ? " invalid" : "")} value={text} disabled={disabled} aria-invalid={bad}
        placeholder={units === "ft-in" ? `12'-6"` : "3.60"} onChange={(e) => setText(e.target.value)} onBlur={commit}
        onKeyDown={(e) => { if (e.key === "Enter") commit(); }} />
      {bad && <span className="tiny" style={{ color: "var(--red)" }}>Use e.g. 12'6", 3.6 m or 3600 mm</span>}
    </label>
  );
}

export function Inspector({ model, floor, derived, selection, units, onOps, onSelect, busy }: {
  model: Model; floor: Floor; derived: DerivedFloor; selection: Selection | null; units: Units; onOps: Ops;
  onSelect: (s: Selection | null) => void; busy: boolean;
}) {
  const fid = floor.id;
  if (selection?.kind === "room") {
    const r = floor.rooms.find((x) => x.id === selection.id);
    const d = derived.rooms.find((x) => x.id === selection.id);
    if (!r || !d) return <p className="muted">Selection no longer exists.</p>;
    const bedrooms = floor.rooms.filter((x) => x.type === "bedroom");
    return (
      <div className="col" style={{ gap: 12 }}>
        <div className="row"><h3 className="grow">{r.name}</h3>{r.locked && <span className="chip info">Locked size</span>}</div>
        <label className="field">Name
          <input className="input" defaultValue={r.name} key={r.id + r.name} disabled={busy}
            onBlur={(e) => e.target.value.trim() && e.target.value !== r.name && onOps([{ op: "update_room", room_id: r.id, name: e.target.value.trim(), floor_id: fid }], "Rename room")} />
        </label>
        <label className="field">Type
          <select className="input" value={r.type} disabled={busy}
            onChange={(e) => onOps([{ op: "update_room", room_id: r.id, type: e.target.value, floor_id: fid }], "Change room type")}>
            {ROOM_TYPES.map((t) => <option key={t} value={t}>{t.replace("_", " ")}</option>)}
          </select>
        </label>
        {r.type === "staircase" && (
          <label className="field">Kind of stair
            <select className="input" value={r.stair_kind ?? "u"} disabled={busy}
              onChange={(e) => onOps([{ op: "update_room", room_id: r.id, stair_kind: e.target.value, floor_id: fid }], "Change stair kind")}>
              <option value="u">U (dog-legged)</option><option value="l">L (quarter turn)</option><option value="straight">Straight</option>
            </select>
          </label>
        )}
        {r.type === "bath" && (
          <label className="field">Attached to
            <select className="input" value={r.attached_to ?? ""} disabled={busy}
              onChange={(e) => onOps([{ op: "update_room", room_id: r.id, attached_to: e.target.value, floor_id: fid }], "Attach bath")}>
              <option value="">Common (not attached)</option>
              {bedrooms.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </select>
          </label>
        )}
        <div className="card flat col">
          <div className="section-title">Clear internal size</div>
          {d.is_rect === false && <p className="tiny muted">Non-rectangular room: sizes are overall extents; resizing moves the longest wall on each side.</p>}
          <div className="row">
            <LengthInput label="Width (X)" value={d.clear_width} units={units} disabled={busy}
              onCommit={(mm) => mm && onOps([{ op: "set_room_size", room_id: r.id, clear_x: mm, floor_id: fid }], "Resize room")} />
            <LengthInput label="Depth (Y)" value={d.clear_depth} units={units} disabled={busy}
              onCommit={(mm) => mm && onOps([{ op: "set_room_size", room_id: r.id, clear_y: mm, floor_id: fid }], "Resize room")} />
          </div>
          <div className="row small"><span className="muted">Clear area</span><span className="spacer" /><span className="mono">{formatArea(d.clear_area, units)}</span></div>
          <label className="check"><input type="checkbox" checked={r.locked} disabled={busy}
            onChange={(e) => onOps([{ op: "update_room", room_id: r.id, locked: e.target.checked, floor_id: fid }], e.target.checked ? "Lock room" : "Unlock room")} />
            Lock dimensions (edits and the assistant will not change them)</label>
        </div>
        <button className="btn danger" disabled={busy} onClick={() => { onOps([{ op: "delete_room", room_id: r.id, floor_id: fid }], "Delete room"); onSelect(null); }}>Delete room</button>
      </div>
    );
  }
  if (selection?.kind === "opening") {
    const o = floor.openings.find((x) => x.id === selection.id);
    const d = derived.openings.find((x) => x.id === selection.id);
    if (!o) return <p className="muted">Selection no longer exists.</p>;
    const upd = (patch: Record<string, unknown>, label: string) => onOps([{ op: "update_opening", opening_id: o.id, floor_id: fid, ...patch }], label);
    const room = floor.rooms.find((x) => x.id === o.room_id);
    return (
      <div className="col" style={{ gap: 12 }}>
        <div className="row"><h3 className="grow">{(d?.tag || o.tag) + " · " + o.kind}</h3>
          <span className={"chip " + (d?.valid ? "ok" : "err")}>{d?.valid ? "Fits wall" : "Invalid"}</span></div>
        <p className="small muted">Hosted on {room?.name ?? "?"} (edge {o.edge}), {o.source === "auto" ? "placed automatically" : "placed by user"}.</p>
        {d?.issues.map((i, k) => <div key={k} className={"notice " + (i.severity === "error" ? "err" : "")}>{i.message}</div>)}
        <label className="field">Kind
          <select className="input" value={o.kind} disabled={busy} onChange={(e) => upd({ kind: e.target.value }, "Change opening kind")}>
            {["door", "window", "ventilator", "opening"].map((k) => <option key={k}>{k}</option>)}
          </select>
        </label>
        <div className="form-grid">
          <LengthInput label="Width" value={o.width} units={units} disabled={busy} onCommit={(mm) => mm && upd({ width: mm }, "Resize opening")} />
          <LengthInput label="Height" value={o.height} units={units} disabled={busy} onCommit={(mm) => mm && upd({ height: mm }, "Opening height")} />
          <LengthInput label="Sill" value={o.sill_height} units={units} disabled={busy} onCommit={(mm) => mm != null && upd({ sill_height: mm }, "Opening sill")} />
          <LengthInput label="Offset from edge start" value={o.offset} units={units} disabled={busy} onCommit={(mm) => mm != null && upd({ offset: mm }, "Move opening")} />
        </div>
        {o.kind === "door" && (
          <div className="row">
            <div className="seg" role="group" aria-label="Swing">
              {(["in", "out"] as const).map((v) => <button key={v} aria-pressed={o.swing === v} disabled={busy} onClick={() => upd({ swing: v }, "Door swing")}>Swing {v}</button>)}
            </div>
            <div className="seg" role="group" aria-label="Hinge">
              {(["start", "end"] as const).map((v) => <button key={v} aria-pressed={o.hinge === v} disabled={busy} onClick={() => upd({ hinge: v }, "Door hinge")}>Hinge {v}</button>)}
            </div>
          </div>
        )}
        <button className="btn danger" disabled={busy} onClick={() => { onOps([{ op: "delete_opening", opening_id: o.id, floor_id: fid }], "Delete opening"); onSelect(null); }}>Delete opening</button>
      </div>
    );
  }
  if (selection?.kind === "dimension" || selection?.kind === "annotation") {
    const ann = floor.annotations.find((a) => a.id === selection.id);
    return (
      <div className="col" style={{ gap: 12 }}>
        <h3>{selection.kind === "dimension" ? "User dimension" : "Annotation"}</h3>
        {ann && (
          <label className="field">Text
            <input className="input" defaultValue={ann.text} key={ann.id + ann.text} disabled={busy}
              onBlur={(e) => e.target.value.trim() && e.target.value !== ann.text && onOps([{ op: "update_annotation", annotation_id: ann.id, text: e.target.value.trim(), floor_id: fid }], "Edit text")} />
          </label>
        )}
        <button className="btn danger" disabled={busy} onClick={() => { onOps([{ op: "delete_entity", entity_id: selection.id, floor_id: fid }], "Delete"); onSelect(null); }}>Delete</button>
      </div>
    );
  }
  const w = model.building.walls;
  const a = derived.areas;
  return (
    <div className="col" style={{ gap: 12 }}>
      <p className="small muted">Select a room, door, window, dimension or text on the drawing to edit it.</p>
      <div className="card flat col">
        <div className="section-title">{derived.name} areas</div>
        {[["Enclosed built-up", a.enclosed_builtup], ["Covered open (sit-out, porch)", a.covered_open], ["Total built-up", a.total_builtup], ["Carpet (clear rooms)", a.carpet]].map(([k, v]) => (
          <div className="row small" key={k as string}><span className="muted">{k}</span><span className="spacer" /><span className="mono">{formatArea(v as number, units)}</span></div>
        ))}
      </div>
      <div className="card flat col">
        <div className="section-title">Walls (all floors)</div>
        <div className="row">
          <LengthInput label="Exterior thickness" value={w.exterior_thickness} units="m" disabled={busy}
            onCommit={(mm) => mm && onOps([{ op: "set_walls", exterior_thickness: mm }], "Exterior wall thickness")} />
          <LengthInput label="Interior thickness" value={w.interior_thickness} units="m" disabled={busy}
            onCommit={(mm) => mm && onOps([{ op: "set_walls", interior_thickness: mm }], "Interior wall thickness")} />
        </div>
        <p className="tiny muted">Thickness in metres (e.g. 0.23). Rooms keep their wall-centreline geometry; clear sizes update.</p>
      </div>
    </div>
  );
}
