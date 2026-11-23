import { useEffect, useRef, useState } from "react";
import { scaleFrom, snapTo, toMetres, tracedReading, unsized, type TracedRoom, type TraceUnit } from "../trace";
import { fmt, useLang, type Key } from "../i18n";
import type { DrawingReading, RoomType } from "../types";

const TYPES: [RoomType, string][] = [["bedroom", "Bedroom"], ["living", "Living / drawing"], ["dining", "Dining"], ["kitchen", "Kitchen"],
  ["bath", "Toilet / bath"], ["sitout", "Sit-out / porch"], ["car_porch", "Car porch"], ["work_area", "Work area"], ["store", "Store"],
  ["staircase", "Stair"], ["passage", "Passage"], ["study", "Study"], ["prayer", "Prayer room"], ["other", "Other"]];
const LABEL = Object.fromEntries(TYPES) as Record<RoomType, string>;  // room names go on the drawing (English)
const SHOWN: Record<RoomType, Key> = { bedroom: "rtBedroom", living: "rtLiving", dining: "rtDining", kitchen: "rtKitchen", bath: "rtBath", sitout: "rtSitout",
  car_porch: "rtCarPorch", work_area: "rtWork", store: "rtStore", staircase: "rtStair", passage: "rtPassage", study: "rtStudy", prayer: "rtPrayer", other: "rtOther" };

/** Trace your own drawing: set the scale from one written measurement, draw a box over each room, type the sizes written
 *  on it. Nothing is read by AI and nothing is built until you press the button and check the result. */
export function TraceDrawing({ file, wallM, onDone, onClose }: {
  file: File; wallM: number; onDone: (r: DrawingReading) => void; onClose: () => void;
}) {
  const [lang, , t] = useLang();
  const [url, setUrl] = useState("");
  const [size, setSize] = useState<[number, number] | null>(null);
  const [step, setStep] = useState<"scale" | "rooms">("scale");
  const [pan, setPan] = useState(false);
  const [zoom, setZoom] = useState(1);
  const [unit, setUnit] = useState<TraceUnit>("m");
  const [line, setLine] = useState<[number, number][]>([]);
  const [lineLen, setLineLen] = useState("");
  const [rooms, setRooms] = useState<TracedRoom[]>([]);
  const [sel, setSel] = useState<number | null>(null);
  const [drag, setDrag] = useState<{ x0: number; y0: number; x1: number; y1: number } | null>(null);
  const svg = useRef<SVGSVGElement>(null);
  useEffect(() => { const u = URL.createObjectURL(file); setUrl(u); return () => URL.revokeObjectURL(u); }, [file]);

  const scale = scaleFrom(line, lineLen, unit);
  const missing = unsized(rooms, unit, scale);
  const at = (e: React.PointerEvent): [number, number] => {
    const m = svg.current!.getScreenCTM()!.inverse();
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(m);
    return [p.x, p.y];
  };
  const tol = () => (size ? 12 * size[0] / svg.current!.getBoundingClientRect().width : 0);  // 12 screen pixels
  const snapXY = ([x, y]: [number, number]): [number, number] => {
    const t = tol();
    return [snapTo(x, rooms.flatMap((r) => [r.x0, r.x1]), t), snapTo(y, rooms.flatMap((r) => [r.y0, r.y1]), t)];
  };
  const down = (e: React.PointerEvent) => {
    if (pan || !size) return;
    if (step === "scale") { setLine(line.length >= 2 ? [at(e)] : [...line, at(e)]); return; }
    (e.target as Element).setPointerCapture?.(e.pointerId);
    const [x, y] = snapXY(at(e));
    setDrag({ x0: x, y0: y, x1: x, y1: y });
  };
  const move = (e: React.PointerEvent) => { if (drag) { const [x, y] = snapXY(at(e)); setDrag({ ...drag, x1: x, y1: y }); } };
  const up = () => {
    if (!drag || !size) return;
    const d = drag;
    setDrag(null);
    if (Math.abs(d.x1 - d.x0) < size[0] / 100 || Math.abs(d.y1 - d.y0) < size[1] / 100) {
      // a tap, not a box: select the (smallest) room under it. Pressing on a shared wall still starts a new box.
      const hit = rooms.filter((r) => d.x0 >= r.x0 && d.x0 <= r.x1 && d.y0 >= r.y0 && d.y0 <= r.y1)
        .sort((a, b) => (a.x1 - a.x0) * (a.y1 - a.y0) - (b.x1 - b.x0) * (b.y1 - b.y0))[0];
      if (hit) setSel(hit.id);
      return;
    }
    const id = Math.max(0, ...rooms.map((r) => r.id)) + 1;
    const n = rooms.filter((r) => r.type === "bedroom").length + 1;
    setRooms([...rooms, { id, name: `Bedroom ${n}`, type: "bedroom", x0: Math.min(d.x0, d.x1), y0: Math.min(d.y0, d.y1), x1: Math.max(d.x0, d.x1), y1: Math.max(d.y0, d.y1), a: "", b: "" }]);
    setSel(id);
  };
  const edit = (id: number, patch: Partial<TracedRoom>) => setRooms(rooms.map((r) => (r.id === id ? { ...r, ...patch } : r)));
  const cur = rooms.find((r) => r.id === sel);
  const sw = size ? size[0] / 400 : 1;  // stroke width that reads at any picture size
  const measured = (r: TracedRoom) => scale ? `${((r.x1 - r.x0) * scale - wallM).toFixed(2)} × ${((r.y1 - r.y0) * scale - wallM).toFixed(2)} m inside` : "";

  return (
    <div className="trace-modal" role="dialog" aria-modal="true" aria-label={t("trTitle")}>
      <header className="trace-head row">
        <strong className="grow">{t("trTitle")}</strong>
        <div className="seg" role="group" aria-label="Step">
          <button aria-pressed={step === "scale"} onClick={() => setStep("scale")}>{t("trStep1")}</button>
          <button aria-pressed={step === "rooms"} onClick={() => setStep("rooms")}>{fmt(t("trStep2"), { n: rooms.length })}</button>
        </div>
        <button className="btn" onClick={onClose}>{t("trCancel")}</button>
      </header>
      <div className="trace-body">
        <div className="trace-stage" style={{ touchAction: pan ? "auto" : "none" }}>
          <div className="trace-canvas" style={{ width: `${zoom * 100}%` }}>
            {url && <img src={url} alt={t("trTitle")} onLoad={(e) => setSize([e.currentTarget.naturalWidth, e.currentTarget.naturalHeight])} draggable={false} />}
            {size && (
              <svg ref={svg} viewBox={`0 0 ${size[0]} ${size[1]}`} className={pan ? "pan" : "draw"} data-testid="trace-svg"
                onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={() => setDrag(null)}>
                {rooms.map((r) => (
                  <g key={r.id}>
                    <rect x={r.x0} y={r.y0} width={r.x1 - r.x0} height={r.y1 - r.y0} className={"trace-room" + (r.id === sel ? " sel" : "")} strokeWidth={sw * (r.id === sel ? 2 : 1.2)} />
                    <text x={(r.x0 + r.x1) / 2} y={(r.y0 + r.y1) / 2} fontSize={sw * 9} textAnchor="middle" className="trace-label">{r.name}</text>
                  </g>
                ))}
                {drag && <rect x={Math.min(drag.x0, drag.x1)} y={Math.min(drag.y0, drag.y1)} width={Math.abs(drag.x1 - drag.x0)} height={Math.abs(drag.y1 - drag.y0)} className="trace-room sel" strokeWidth={sw * 2} />}
                {line.length > 0 && <polyline points={line.map((p) => p.join(",")).join(" ")} className="trace-line" strokeWidth={sw * 2} />}
                {line.map((p, i) => <circle key={i} cx={p[0]} cy={p[1]} r={sw * 4} className="trace-dot" />)}
              </svg>
            )}
          </div>
        </div>
        <aside className="trace-side col">
          <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
            <label className="check small"><input type="checkbox" checked={pan} onChange={(e) => setPan(e.target.checked)} />{t("trMove")}</label>
            <label className="field tiny grow">{t("trZoom")}<input type="range" min={1} max={4} step={0.25} value={zoom} onChange={(e) => setZoom(Number(e.target.value))} /></label>
          </div>
          <label className="field small">{t("trUnits")}
            <select className="input" value={unit} onChange={(e) => setUnit(e.target.value as TraceUnit)}>
              <option value="m">{t("trM")}</option><option value="cm">{t("trCm")}</option><option value="ft">{t("trFt")}</option>
            </select></label>
          {step === "scale" ? (
            <>
              <p className="small" style={{ margin: 0 }}>{t("trScaleHelp")}</p>
              <label className="field small">{t("trThat")}<input className="input mono" inputMode="decimal" value={lineLen} onChange={(e) => setLineLen(e.target.value)} placeholder={unit === "cm" ? "978" : unit === "ft" ? "32" : "9.78"} /></label>
              <span className="tiny muted">{line.length < 2 ? fmt(t("trTapMore"), { n: 2 - line.length }) : scale ? t("trScaleSet") : t("trTypeIt")}</span>
              <button className="btn primary" onClick={() => setStep("rooms")}>{t("trNext")}</button>
            </>
          ) : (
            <>
              <p className="small" style={{ margin: 0 }}>{t("trRoomsHelp")}</p>
              {cur && (
                <div className="card flat col trace-room-form" data-testid="trace-room-form">
                  <div className="row" style={{ gap: 6 }}>
                    <label className="field small grow">{t("trRoom")}<select className="input" value={cur.type} onChange={(e) => {
                      const type = e.target.value as RoomType;
                      const n = rooms.filter((r) => r.type === type && r.id !== cur.id).length + 1;
                      edit(cur.id, { type, name: type === "bedroom" ? `Bedroom ${n}` : `${LABEL[type]}${n > 1 ? ` ${n}` : ""}` });
                    }}>{TYPES.map(([v, l]) => <option key={v} value={v}>{lang === "ml" ? `${t(SHOWN[v])} (${l})` : l}</option>)}</select></label>
                    <label className="field small grow">{t("trName")}<input className="input" value={cur.name} onChange={(e) => edit(cur.id, { name: e.target.value })} /></label>
                  </div>
                  <div className="row" style={{ gap: 6, alignItems: "flex-end" }}>
                    <label className="field small grow">{t("trSize")}<input className="input mono" inputMode="decimal" aria-label={t("trSize1")} value={cur.a} onChange={(e) => edit(cur.id, { a: e.target.value })} /></label>
                    <span className="small" style={{ paddingBottom: 8 }}>×</span>
                    <label className="field small grow"><span className="sr-only">{t("trSize2")}</span><input className="input mono" inputMode="decimal" aria-label={t("trSize2")} value={cur.b} onChange={(e) => edit(cur.id, { b: e.target.value })} /></label>
                  </div>
                  {measured(cur) && <span className="tiny muted">{fmt(t("trMeasured"), { x: measured(cur) })}</span>}
                  <button className="btn sm ghost danger" style={{ alignSelf: "flex-start" }} onClick={() => { setRooms(rooms.filter((r) => r.id !== cur.id)); setSel(null); }}>{t("trRemove")}</button>
                </div>
              )}
              {rooms.length > 0 && (
                <ul className="trace-list small">
                  {rooms.map((r) => (
                    <li key={r.id}><button className={"list-item" + (r.id === sel ? " active" : "")} onClick={() => setSel(r.id)}>
                      {r.name}<span className="tiny muted grow" style={{ textAlign: "right" }}>{toMetres(r.a, unit) && toMetres(r.b, unit) ? `${r.a} × ${r.b} ${unit}` : scale ? t("trFromScale") : t("trNeedsSize")}</span>
                    </button></li>
                  ))}
                </ul>
              )}
              {missing.length > 0 && <div className="notice small">{fmt(t("trMissing"), { n: missing.length })}</div>}
              <button className="btn primary" disabled={rooms.length < 2 || missing.length > 0 || !size}
                onClick={() => onDone(tracedReading(rooms, size![0], size![1], unit, scale, wallM))}>{t("trBuild")}</button>
              {rooms.length < 2 && <span className="tiny muted">{t("trTwo")}</span>}
            </>
          )}
        </aside>
      </div>
    </div>
  );
}
