import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { DerivedFloor, Floor, Units, XY } from "../types";
import { formatLength, snap, snapModule } from "../units";
import { boundsOf, edgeSide, fit, gridStep, movePreview, nearestEdge, pointInPolygon, toScreen, toWorld, zoomAt, type View } from "../view";
import { PlanDrawing, ringsPath, type Layers, type Underlay } from "./PlanDrawing";
import type { Derived } from "../types";
import { FURNITURE } from "../house3d";

const TOOL_KEY: Record<string, string> = { select: "V", pan: "H", room: "R", door: "D", window: "W", dimension: "M", text: "T" };

export type Tool = "select" | "pan" | "room" | "door" | "window" | "dimension" | "text";
export interface Selection { kind: "room" | "opening" | "dimension" | "annotation" | "tree" | "service" | "furniture"; id: string }

type Drag =
  | { type: "pan"; sx: number; sy: number; view: View }
  | { type: "move"; roomId: string; start: XY; d: XY }
  | { type: "tree"; treeId: string; start: XY; d: XY }
  | { type: "service"; serviceId: string; start: XY; d: XY }
  | { type: "furniture"; itemId: string; start: XY; d: XY }
  | { type: "edge"; roomId: string; side: "N" | "S" | "E" | "W"; edge: [XY, XY]; start: XY; delta: number }
  | { type: "rect"; start: XY; end: XY };

const TOOL_HINT: Record<Tool, string> = {
  select: "Click to select · drag a room to move it · drag a blue handle to move a wall",
  pan: "Drag to pan · scroll to zoom",
  room: "Drag a rectangle (wall centrelines) to add a room",
  door: "Click on a wall to place a 900 mm door",
  window: "Click on an exterior wall to place a 1200 mm window",
  dimension: "Click two points to add a dimension",
  text: "Click to place a text annotation",
};

export function CadCanvas(props: {
  floor: DerivedFloor; modelFloor: Floor; plot: XY[]; setbackRect: XY[] | null; layers: Layers; units: Units;
  tool: Tool; snapOn: boolean; selection: Selection | null; errorIds: Set<string>; busy: boolean;
  onSelect: (s: Selection | null) => void;
  onOps: (ops: Record<string, unknown>[], label: string) => void;
  onTool: (t: Tool) => void; fitSignal: number; site?: Derived["site"]; underlays?: Underlay[]; hideTools?: boolean;
}) {
  const { floor, plot, layers, units, tool, snapOn, selection } = props;
  const wrap = useRef<HTMLDivElement>(null);
  const [view, setView] = useState<View>({ cx: 0, cy: 0, scale: 0.05, width: 800, height: 600 });
  const [drag, setDrag] = useState<Drag | null>(null);
  const [cursor, setCursor] = useState<XY | null>(null);
  const [dimStart, setDimStart] = useState<XY | null>(null);
  const [space, setSpace] = useState(false);
  const [sized, setSized] = useState(false);
  const module = snapModule(units);

  const bounds = useMemo(() => {
    // Easy mode frames the plot, so the house is drawn large; CAD mode also shows the roads around it
    const pts = plot.length ? [...plot, ...(props.hideTools ? [] : (props.site?.roads ?? []).flatMap((r) => r.polygon ?? []))] : floor.rooms.flatMap((r) => r.polygon);
    return pts.length ? boundsOf(pts) : ([0, 0, 10000, 10000] as [number, number, number, number]);
  }, [plot, floor, props.site]);

  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(() => {
      const r = el.getBoundingClientRect();
      setView((v) => ({ ...v, width: Math.max(r.width, 0), height: Math.max(r.height - 28, 0) }));
      if (r.width > 0) setSized(true);
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  useEffect(() => {
    setView((v) => fit(v, [bounds[0] - 2500, bounds[1] - 2500, bounds[2] + 2500, bounds[3] + 4500]));  // room above for the view buttons
    // refit when asked, when the floor changes, or once the canvas has a real size
  }, [props.fitSignal, floor.floor_id, sized]); // eslint-disable-line react-hooks/exhaustive-deps

  const fitAll = () => setView((v) => fit(v, [bounds[0] - 2500, bounds[1] - 2500, bounds[2] + 2500, bounds[3] + 4500]));
  const selectionBounds = (): [number, number, number, number] | null => {
    if (selection?.kind === "room") { const r = floor.rooms.find((x) => x.id === selection.id); return r ? boundsOf(r.polygon) : null; }
    if (selection?.kind === "opening") {
      const o = floor.openings.find((x) => x.id === selection.id);
      return o?.start && o.end ? boundsOf([o.start, o.end]) : null;
    }
    return null;
  };
  const zoomToSelection = () => {
    const b = selectionBounds();
    if (b) setView((v) => fit(v, [b[0] - 1500, b[1] - 1500, b[2] + 1500, b[3] + 1500]));
  };
  const [showKeys, setShowKeys] = useState(false);
  useEffect(() => {
    const keys = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (e.ctrlKey || e.metaKey || e.altKey || t?.closest?.("input, textarea, select, [contenteditable]")) return;
      if (e.key === "+" || e.key === "=") setView((v) => zoomAt(v, v.width / 2, v.height / 2, 1.25));
      else if (e.key === "-" || e.key === "_") setView((v) => zoomAt(v, v.width / 2, v.height / 2, 0.8));
      else if (e.key === "f" || e.key === "F") fitAll();
      else if (e.key === "z" || e.key === "Z") zoomToSelection();
      else if (e.key === "?") setShowKeys((x) => !x);
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", keys);
    return () => window.removeEventListener("keydown", keys);
  });
  useEffect(() => {
    const down = (e: KeyboardEvent) => { if (e.code === "Space" && !(e.target instanceof HTMLInputElement) && !(e.target instanceof HTMLTextAreaElement)) setSpace(true); };
    const up = (e: KeyboardEvent) => { if (e.code === "Space") setSpace(false); };
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    return () => { window.removeEventListener("keydown", down); window.removeEventListener("keyup", up); };
  }, []);
  useEffect(() => { setDimStart(null); }, [tool]);

  const svgPoint = (e: React.PointerEvent | React.WheelEvent): XY => {
    const r = (e.currentTarget as SVGElement).closest("svg")!.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top];
  };
  const worldAt = (e: React.PointerEvent): XY => {
    const [sx, sy] = svgPoint(e);
    const w = toWorld(view, sx, sy);
    return snapOn ? [snap(w[0], module), snap(w[1], module)] : w;
  };

  const roomById = useCallback((id: string) => floor.rooms.find((r) => r.id === id), [floor]);

  const onWheel = (e: React.WheelEvent) => {
    const [sx, sy] = svgPoint(e);
    setView((v) => zoomAt(v, sx, sy, e.deltaY < 0 ? 1.15 : 1 / 1.15));
  };

  const onPointerDown = (e: React.PointerEvent) => {
    if (props.busy) return;
    (e.currentTarget as Element).setPointerCapture?.(e.pointerId);
    const [sx, sy] = svgPoint(e);
    if (e.button === 1 || tool === "pan" || space) {
      setDrag({ type: "pan", sx, sy, view });
      return;
    }
    const w = worldAt(e);
    const raw = toWorld(view, sx, sy);
    if (tool === "room") { setDrag({ type: "rect", start: w, end: w }); return; }
    if (tool === "door" || tool === "window") {
      const tol = 14 / view.scale;
      let best: { roomId: string; edge: number; along: number; length: number; d: number } | null = null;
      for (const r of floor.rooms) {
        if (!r.valid) continue;
        const ne = nearestEdge(raw, r.polygon);
        // prefer the room the click is inside of, on equal distance
        const inside = pointInPolygon(raw, r.polygon) ? -1 : 0;
        if (ne.d < tol && (!best || ne.d + inside < best.d)) best = { roomId: r.id, edge: ne.edge, along: ne.along, length: ne.length, d: ne.d + inside };
      }
      if (!best) return;
      const width = tool === "door" ? 900 : 1200;
      const offset = Math.max(0, Math.min(best.length - width, snap(best.along - width / 2, module)));
      props.onOps([{ op: "add_opening", room_id: best.roomId, edge: best.edge, kind: tool, width, offset, floor_id: props.modelFloor.id }],
        `Add ${tool}`);
      return;
    }
    if (tool === "dimension") {
      if (!dimStart) { setDimStart(w); return; }
      if (Math.hypot(w[0] - dimStart[0], w[1] - dimStart[1]) > 1) {
        props.onOps([{ op: "add_dimension", p1: { x: dimStart[0], y: dimStart[1] }, p2: { x: w[0], y: w[1] }, offset: 600, floor_id: props.modelFloor.id }], "Add dimension");
      }
      setDimStart(null);
      return;
    }
    if (tool === "text") {
      const text = window.prompt("Annotation text");
      if (text && text.trim()) props.onOps([{ op: "add_annotation", position: { x: w[0], y: w[1] }, text: text.trim(), floor_id: props.modelFloor.id }], "Add text");
      return;
    }
    // select tool: background click clears the selection
    props.onSelect(null);
  };

  const onPointerMove = (e: React.PointerEvent) => {
    const [sx, sy] = svgPoint(e);
    const w = worldAt(e);
    setCursor(w);
    if (!drag) return;
    if (drag.type === "pan") {
      setView({ ...drag.view, cx: drag.view.cx - (sx - drag.sx) / drag.view.scale, cy: drag.view.cy + (sy - drag.sy) / drag.view.scale });
    } else if (drag.type === "move" || drag.type === "tree" || drag.type === "service" || drag.type === "furniture") {
      setDrag({ ...drag, d: [w[0] - drag.start[0], w[1] - drag.start[1]] });
    } else if (drag.type === "edge") {
      const out = drag.side === "E" ? w[0] - drag.start[0] : drag.side === "W" ? drag.start[0] - w[0] : drag.side === "N" ? w[1] - drag.start[1] : drag.start[1] - w[1];
      setDrag({ ...drag, delta: out });
    } else if (drag.type === "rect") {
      setDrag({ ...drag, end: w });
    }
  };

  const onPointerUp = () => {
    if (!drag) return;
    if (drag.type === "move" && Math.hypot(drag.d[0], drag.d[1]) >= module / 2) {
      const pv = preview(drag);
      if (pv.swapWith) props.onOps([{ op: "swap_rooms", room_a: drag.roomId, room_b: pv.swapWith.id, floor_id: props.modelFloor.id }], "Swap rooms");
      else props.onOps([{ op: "move_room", room_id: drag.roomId, dx: drag.d[0], dy: drag.d[1], floor_id: props.modelFloor.id }], "Move room");
    } else if (drag.type === "tree" && Math.hypot(drag.d[0], drag.d[1]) >= 100) {
      props.onOps([{ op: "move_tree", tree_id: drag.treeId, dx: drag.d[0], dy: drag.d[1] }], "Move tree");
    } else if (drag.type === "furniture" && Math.hypot(drag.d[0], drag.d[1]) >= 50) {
      props.onOps([{ op: "move_furniture", furniture_id: drag.itemId, dx: drag.d[0], dy: drag.d[1], floor_id: props.modelFloor.id }], "Move furniture");
    } else if (drag.type === "service" && Math.hypot(drag.d[0], drag.d[1]) >= 100) {
      props.onOps([{ op: "move_service", service_id: drag.serviceId, dx: drag.d[0], dy: drag.d[1] }], "Move well / tank / pit");
    } else if (drag.type === "edge" && Math.abs(drag.delta) >= module / 2) {
      props.onOps([{ op: "move_edge", room_id: drag.roomId, side: drag.side, delta: drag.delta, floor_id: props.modelFloor.id }], "Move wall");
    } else if (drag.type === "rect") {
      const [x0, y0] = drag.start;
      const [x1, y1] = drag.end;
      const wdt = Math.abs(x1 - x0), dep = Math.abs(y1 - y0);
      if (wdt >= 600 && dep >= 600) {
        const name = window.prompt("Room name", "New Room");
        if (name) props.onOps([{ op: "add_room", name, type: "other", x: Math.min(x0, x1), y: Math.min(y0, y1), width: wdt, depth: dep, floor_id: props.modelFloor.id }], "Add room");
      }
    }
    setDrag(null);
  };

  const preview = (dr: Extract<Drag, { type: "move" }>) =>
    movePreview(floor.rooms, dr.roomId, dr.d, [dr.start[0] + dr.d[0], dr.start[1] + dr.d[1]], plot, props.setbackRect);

  const startRoomDrag = (e: React.PointerEvent, id: string) => {
    if (tool !== "select" || space || e.button !== 0 || props.busy) return;
    e.stopPropagation();
    (e.currentTarget as Element).setPointerCapture?.(e.pointerId);
    props.onSelect({ kind: "room", id });
    const room = props.modelFloor.rooms.find((r) => r.id === id);
    if (room) setDrag({ type: "move", roomId: id, start: worldAt(e), d: [0, 0] });
  };

  // geometry for the view transform
  const m = `matrix(${view.scale} 0 0 ${-view.scale} ${view.width / 2 - view.cx * view.scale} ${view.height / 2 + view.cy * view.scale})`;
  const selRoom = selection?.kind === "room" ? roomById(selection.id) : undefined;
  const selOpening = selection?.kind === "opening" ? floor.openings.find((o) => o.id === selection.id) : undefined;

  const grid = useMemo(() => {
    if (!layers.grid) return null;
    const step = gridStep(view.scale, units);
    const [x0, y1] = toWorld(view, 0, 0);
    const [x1, y0] = toWorld(view, view.width, view.height);
    const lines: JSX.Element[] = [];
    const major = step * 5;
    for (let x = Math.floor(x0 / step) * step; x <= x1 && lines.length < 600; x += step) {
      const [sx] = toScreen(view, x, 0);
      lines.push(<line key={"x" + x} x1={sx} x2={sx} y1={0} y2={view.height} stroke={Math.abs(x % major) < 1 ? "var(--grid-major)" : "var(--grid-minor)"} strokeWidth={1} />);
    }
    for (let y = Math.floor(y0 / step) * step; y <= y1 && lines.length < 1200; y += step) {
      const [, sy] = toScreen(view, 0, y);
      lines.push(<line key={"y" + y} y1={sy} y2={sy} x1={0} x2={view.width} stroke={Math.abs(y % major) < 1 ? "var(--grid-major)" : "var(--grid-minor)"} strokeWidth={1} />);
    }
    return lines;
  }, [view, layers.grid, units]);

  const handles = selRoom && selRoom.valid && tool === "select"
    ? selRoom.polygon.map((a, i) => {
        const b = selRoom.polygon[(i + 1) % selRoom.polygon.length];
        const side = edgeSide(a, b);
        if (!side) return null;
        const [hx, hy] = toScreen(view, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2);
        return (
          <rect key={i} className="handle" x={hx - 5} y={hy - 5} width={10} height={10} rx={2}
            aria-label={`Move ${side} wall of ${selRoom.name}`}
            onPointerDown={(e) => {
              if (props.busy) return;
              e.stopPropagation();
              (e.currentTarget as Element).setPointerCapture?.(e.pointerId);
              setDrag({ type: "edge", roomId: selRoom.id, side, edge: [a, b], start: worldAt(e), delta: 0 });
            }} />
        );
      })
    : null;

  let ghost: JSX.Element | null = null;
  if (drag?.type === "move") {
    const r = roomById(drag.roomId);
    if (r) ghost = <path className={preview(drag).problem ? "ghost bad" : "ghost"} d={ringsPath([r.polygon.map((p) => [p[0] + drag.d[0], p[1] + drag.d[1]] as XY)])} />;
  } else if (drag?.type === "edge") {
    const [a, b] = drag.edge;
    const s = drag.side;
    const off: XY = s === "E" ? [drag.delta, 0] : s === "W" ? [-drag.delta, 0] : s === "N" ? [0, drag.delta] : [0, -drag.delta];
    ghost = <path className="ghost" d={`M${a[0]} ${a[1]} L${b[0]} ${b[1]} L${b[0] + off[0]} ${b[1] + off[1]} L${a[0] + off[0]} ${a[1] + off[1]} Z`} />;
  } else if (drag?.type === "rect") {
    const [x0, y0] = drag.start, [x1, y1] = drag.end;
    ghost = <rect className="ghost" x={Math.min(x0, x1)} y={Math.min(y0, y1)} width={Math.abs(x1 - x0)} height={Math.abs(y1 - y0)} />;
  }

  const dragLabel = drag?.type === "edge" ? `Wall ${drag.side} ${drag.delta >= 0 ? "+" : ""}${formatLength(drag.delta, units)}`
    : drag?.type === "move" ? ((pv) => pv.swapWith ? `Drop to swap with ${pv.swapWith.name}` : pv.problem ? `Not allowed here: ${pv.problem}`
      : `Move ${formatLength(drag.d[0], units)}, ${formatLength(drag.d[1], units)}`)(preview(drag))
    : drag?.type === "rect" ? `${formatLength(Math.abs(drag.end[0] - drag.start[0]), units)} x ${formatLength(Math.abs(drag.end[1] - drag.start[1]), units)} (centreline)`
    : null;

  return (
    <div className="cad" ref={wrap}>
      {!props.hideTools && <div className="cad-tools" role="toolbar" aria-label="Drawing tools">
        {(["select", "pan", "room", "door", "window", "dimension", "text"] as Tool[]).map((t) => (
          <button key={t} className="btn sm" aria-pressed={tool === t} onClick={() => props.onTool(t)} title={`${TOOL_HINT[t]} (key ${TOOL_KEY[t]})`}
            aria-keyshortcuts={TOOL_KEY[t]}>
            {t[0].toUpperCase() + t.slice(1)}<kbd className="tool-key" aria-hidden>{TOOL_KEY[t]}</kbd>
          </button>
        ))}
      </div>}
      <div className="cad-view">
        <button className="btn sm ghost" onClick={() => setView((v) => zoomAt(v, v.width / 2, v.height / 2, 1.25))} aria-label="Zoom in">+</button>
        <button className="btn sm ghost" onClick={() => setView((v) => zoomAt(v, v.width / 2, v.height / 2, 0.8))} aria-label="Zoom out">−</button>
        <button className="btn sm" onClick={fitAll} title="Fit the whole plan (F)">Fit</button>
        {selectionBounds() && <button className="btn sm" onClick={zoomToSelection} title="Zoom to the selected room or opening (Z)">Zoom to selection</button>}
        {!props.hideTools && <button className="btn sm ghost" onClick={() => setShowKeys((x) => !x)} aria-expanded={showKeys} title="Keyboard shortcuts (?)">?</button>}
      </div>
      {showKeys && (
        <div className="cad-keys card" role="dialog" aria-label="Keyboard shortcuts">
          <div className="row"><strong className="grow">Keyboard shortcuts</strong><button className="btn sm ghost" onClick={() => setShowKeys(false)} aria-label="Close">✕</button></div>
          <dl>
            {[["V H R D W M T", "Select, pan, room, door, window, dimension, text"], ["Space + drag", "Pan"], ["+ / −", "Zoom in / out"], ["F", "Fit the whole plan"],
              ["Z", "Zoom to the selection"], ["Delete", "Delete the selection"], ["Ctrl+Z / Ctrl+Y", "Undo / redo"], ["Esc", "Clear the selection"], ["?", "Show or hide this list"]]
              .map(([k, v]) => <div key={k} className="row"><dt><kbd>{k}</kbd></dt><dd className="grow small">{v}</dd></div>)}
          </dl>
        </div>
      )}
      <svg onWheel={onWheel} onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp}
        onPointerLeave={() => setCursor(null)} style={{ cursor: drag?.type === "pan" || tool === "pan" || space ? "grab" : tool === "select" ? "default" : "crosshair", height: "calc(100% - 28px)" }}
        role="application" aria-label={`${floor.name} plan drawing`}>
        <rect x={0} y={0} width={view.width} height={view.height} fill="var(--paper)" />
        {grid}
        <g transform={m}>
          <PlanDrawing floor={floor} plot={plot} layers={layers} setbackRect={props.setbackRect} site={props.site} underlays={props.underlays} />
          {floor.rooms.filter((r) => r.valid).map((r) => (
            <path key={r.id} d={ringsPath([r.polygon])}
              className={selection?.kind === "room" && selection.id === r.id ? "room-sel" : props.errorIds.has(r.id) ? "room-hit room-err" : "room-hit"}
              onPointerDown={(e) => startRoomDrag(e, r.id)}>
              <title>{`${r.name} — ${r.label}, ${r.area_label}${r.locked ? " (locked)" : ""}`}</title>
            </path>
          ))}
          {layers.openings && floor.openings.filter((o) => o.start && o.end).map((o) => (
            <path key={o.id + "hit"} d={`M${o.start![0]} ${o.start![1]} L${o.end![0]} ${o.end![1]}`}
              className={selOpening?.id === o.id ? "opening-sel" : "opening-hit"} vectorEffect="non-scaling-stroke"
              stroke={!o.valid ? "var(--red)" : undefined} strokeWidth={!o.valid ? 4 : undefined}
              onPointerDown={(e) => { if (tool !== "select") return; e.stopPropagation(); props.onSelect({ kind: "opening", id: o.id }); }}>
              <title>{`${o.tag} ${o.kind} ${formatLength(o.width, units)}${o.valid ? "" : " — invalid"}`}</title>
            </path>
          ))}
          {floor.dimensions.filter((d) => d.kind === "user" && d.id).map((d) => {
            const a: XY = [d.p1[0] + d.dir[0] * d.distance, d.p1[1] + d.dir[1] * d.distance];
            const b: XY = [d.p2[0] + d.dir[0] * d.distance, d.p2[1] + d.dir[1] * d.distance];
            const sel = selection?.kind === "dimension" && selection.id === d.id;
            return <path key={d.id!} d={`M${a[0]} ${a[1]} L${b[0]} ${b[1]}`} className={sel ? "opening-sel" : "opening-hit"} vectorEffect="non-scaling-stroke"
              onPointerDown={(e) => { if (tool !== "select") return; e.stopPropagation(); props.onSelect({ kind: "dimension", id: d.id! }); }} />;
          })}
          {floor.annotations.map((a) => (
            <circle key={a.id + "hit"} cx={a.position[0]} cy={a.position[1]} r={Math.max(a.height, 6 / view.scale)} fill="transparent"
              stroke={selection?.kind === "annotation" && selection.id === a.id ? "var(--select)" : "none"} vectorEffect="non-scaling-stroke"
              onPointerDown={(e) => { if (tool !== "select") return; e.stopPropagation(); props.onSelect({ kind: "annotation", id: a.id }); }} />
          ))}
          {floor.level === 0 && layers.plot && props.site?.services?.items.map((sv) => {
            const moving = drag?.type === "service" && drag.serviceId === sv.id ? drag.d : [0, 0];
            return (
              <circle key={sv.id + "hit"} cx={sv.center[0] + moving[0]} cy={sv.center[1] + moving[1]} r={Math.max(Math.max(sv.size_x, sv.size_y) / 2 + 150, 9 / view.scale)}
                className={selection?.kind === "service" && selection.id === sv.id ? "tree-sel" : "tree-hit"} data-testid={`service-hit-${sv.kind}`}
                onPointerDown={(e) => {
                  if (tool !== "select" || props.busy || e.button !== 0) return;
                  e.stopPropagation();
                  (e.currentTarget as Element).setPointerCapture?.(e.pointerId);
                  props.onSelect({ kind: "service", id: sv.id });
                  setDrag({ type: "service", serviceId: sv.id, start: worldAt(e), d: [0, 0] });
                }}><title>{`${sv.label}: drag to move`}</title></circle>
            );
          })}
          {floor.level === 0 && layers.plot && props.site?.trees?.map((t) => {
            const moving = drag?.type === "tree" && drag.treeId === t.id ? drag.d : [0, 0];
            return (
              <circle key={t.id + "hit"} cx={t.center[0] + moving[0]} cy={t.center[1] + moving[1]} r={Math.max(500, 9 / view.scale)}
                className={selection?.kind === "tree" && selection.id === t.id ? "tree-sel" : "tree-hit"}
                onPointerDown={(e) => {
                  if (tool !== "select" || props.busy || e.button !== 0) return;
                  e.stopPropagation();
                  (e.currentTarget as Element).setPointerCapture?.(e.pointerId);
                  props.onSelect({ kind: "tree", id: t.id });
                  setDrag({ type: "tree", treeId: t.id, start: worldAt(e), d: [0, 0] });
                }}><title>{`${t.kind} tree: drag to move`}</title></circle>
            );
          })}
          {layers.furniture && floor.furniture?.map((f) => {
            const moving = drag?.type === "furniture" && drag.itemId === f.id ? drag.d : [0, 0];
            const c = FURNITURE[f.kind], t = (f.rotation_deg * Math.PI) / 180, cos = Math.cos(t), sin = Math.sin(t);
            const pts = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([i, j]) => {
              const u = (i * c.w) / 2, v = (j * c.d) / 2;
              return `${f.position[0] + moving[0] + u * cos - v * sin},${f.position[1] + moving[1] + u * sin + v * cos}`;
            }).join(" ");
            return (
              <polygon key={f.id + "hit"} points={pts} data-testid={`furniture-hit-${f.kind}`}
                className={selection?.kind === "furniture" && selection.id === f.id ? "tree-sel" : "tree-hit"}
                onPointerDown={(e) => {
                  if (tool !== "select" || props.busy || e.button !== 0) return;
                  e.stopPropagation();
                  (e.currentTarget as Element).setPointerCapture?.(e.pointerId);
                  props.onSelect({ kind: "furniture", id: f.id });
                  setDrag({ type: "furniture", itemId: f.id, start: worldAt(e), d: [0, 0] });
                }}><title>{`${f.kind.replace("_", " ")}: drag to move`}</title></polygon>
            );
          })}
          {ghost}
          {dimStart && cursor && <path className="dim-line" d={`M${dimStart[0]} ${dimStart[1]} L${cursor[0]} ${cursor[1]}`} />}
        </g>
        {handles}
      </svg>
      {dragLabel && <div className="cad-hint">{dragLabel}</div>}
      {!props.hideTools && <div className="cad-status" aria-live="polite">
        <span>{cursor ? `X ${formatLength(cursor[0], units)}  Y ${formatLength(cursor[1], units)}` : "—"}</span>
        <span>Zoom {(view.scale * 1000).toFixed(0)} px/m</span>
        <span>Snap {snapOn ? formatLength(module, units) : "off"}</span>
        {selection && <span>Selected: {selection.kind === "room" ? (floor.rooms.find((r) => r.id === selection.id)?.name ?? "room")
          : selection.kind === "opening" ? (floor.openings.find((o) => o.id === selection.id)?.tag || "opening") : selection.kind}</span>}
        <span className="grow" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{TOOL_HINT[tool]}</span>
      </div>}
    </div>
  );
}
