import { useMemo } from "react";
import { furnish, hasPlaced, placedFurniture, type Box } from "../house3d";
import { mepLayout } from "../mep";
import type { Derived, DerivedDim, DerivedFloor, XY } from "../types";

export interface Underlay { lines: number[][]; texts: { x: number; y: number; h: number; text: string; rot: number }[]; offset: { x: number; y: number } }

export interface Layers {
  grid: boolean; plot: boolean; walls: boolean; openings: boolean; labels: boolean; dimensions: boolean; areas: boolean; stairs: boolean;
  furniture?: boolean;
  mep?: boolean;  // electrical and plumbing points
}
export const DEFAULT_LAYERS: Layers = { grid: true, plot: true, walls: true, openings: true, labels: true, dimensions: true, areas: false, stairs: true, furniture: true };

/** Plan symbols for the furniture the 3D view places (same rules, so 2D and 3D always agree). */
function FurnitureSymbols({ floor }: { floor: DerivedFloor }) {
  const items = useMemo(() => floorFurniture(floor), [floor]);
  return <g className="furn">{items.flatMap((b, i) => symbolLines(b).map((l, k) => <path key={`${i}-${k}`} d={path(l.pts, l.closed)} />))}</g>;
}

function MepSymbols({ floor, site, size }: { floor: DerivedFloor; site?: Derived["site"]; size: number }) {
  const { points, drains } = useMemo(() => mepLayout(floor, site?.services?.items, floor.level === 0), [floor, site]);
  return (
    <g className="mep" data-testid="mep-layer">
      {drains.map((d, i) => <path key={i} className="mep-drain" d={path(d, false)} />)}
      {points.map((p, i) => (
        <g key={i} className={`mep-pt mep-${p.kind}`}>
          <circle cx={p.at[0]} cy={p.at[1]} r={size * 0.55} />
          <WorldText x={p.at[0]} y={p.at[1] - size * 0.22} size={size * (p.kind.length > 1 ? 0.45 : 0.6)} className="mep-text">{p.kind}</WorldText>
        </g>
      ))}
    </g>
  );
}

/** Outline polylines of a furniture plan symbol (plan mm); shared by the SVG plan and the presentation board. */
export function symbolLines(b: Box): { pts: XY[]; closed: boolean }[] {
  const len = Math.hypot(b.b[0] - b.a[0], b.b[1] - b.a[1]) || 1;
  const u: XY = [(b.b[0] - b.a[0]) / len, (b.b[1] - b.a[1]) / len];
  const f = b.face ?? [-u[1], u[0]];
  const c: XY = [(b.a[0] + b.b[0]) / 2, (b.a[1] + b.b[1]) / 2];
  const hw = len / 2, hd = b.thickness / 2;
  // P(across, front): across along a-b, front towards the face (-hd = against the wall)
  const P = (s: number, t: number): XY => [c[0] + u[0] * s + f[0] * t, c[1] + u[1] * s + f[1] * t];
  const rect = (s0: number, t0: number, s1: number, t1: number) => ({ pts: [P(s0, t0), P(s1, t0), P(s1, t1), P(s0, t1)], closed: true });
  const line = (s0: number, t0: number, s1: number, t1: number) => ({ pts: [P(s0, t0), P(s1, t1)], closed: false });
  const ell = (s: number, t: number, rs: number, rt: number) => {
    const pts: XY[] = [];
    for (let k = 0; k < 20; k++) { const a = (k / 20) * Math.PI * 2; pts.push(P(s + Math.cos(a) * rs, t + Math.sin(a) * rt)); }
    return { pts, closed: true };
  };
  const outline = rect(-hw, -hd, hw, hd);
  switch (b.model) {
    case "bedDouble": case "bedSingle":
      return [outline, ...(hw > 600 ? [rect(-hw + 80, -hd + 70, -40, -hd + 420), rect(40, -hd + 70, hw - 80, -hd + 420)] : [rect(-hw + 80, -hd + 70, hw - 80, -hd + 420)]),
        line(-hw, -hd + 700, hw, -hd + 700), { pts: [P(-hw, -hd + 700), P(-hw + 380, -hd + 1080), P(hw, -hd + 1080)], closed: false }];
    case "loungeSofa": return [outline, rect(-hw, -hd, hw, -hd + 200), rect(-hw, -hd, -hw + 160, hd), rect(hw - 160, -hd, hw, hd)];
    case "chair": case "chairDesk": return [outline, line(-hw, -hd + 60, hw, -hd + 60)];
    case "toilet": return [rect(-hw + 20, -hd, hw - 20, -hd + 200), ell(0, -hd + 420, hw - 40, 230)];
    case "bathroomSink": case "kitchenSink": return [outline, ell(0, 0, Math.min(hw, 400) - 60, hd - 70)];
    case "kitchenStove": return [outline, ell(-hw / 2, 0, 100, 100), ell(hw / 2, 0, 100, 100)];
    case "kitchenFridgeLarge": return [outline, line(-hw, -hd, hw, hd), line(-hw, hd, hw, -hd)];
    case "washer": return [outline, ell(0, 0, hw - 80, hd - 80)];
    case "pottedPlant": return [ell(0, 0, hw, hd), ell(0, 0, hw * 0.45, hd * 0.45)];
    case "car": return [rect(-hw, -hd + 80, hw, hd - 80), line(-hw + 120, hd * 0.35, hw - 120, hd * 0.35), line(-hw + 120, -hd * 0.45, hw - 120, -hd * 0.45)];
    case "televisionModern": return [rect(-hw, -hd + 20, hw, hd - 20)];
    default: return [outline];
  }
}

/** The furniture anchors of a floor, as placed in the 3D view. */
export function floorFurniture(floor: DerivedFloor): Box[] {
  return [...placedFurniture(floor.furniture, 0, 0), ...floor.rooms.filter((r) => r.valid && !hasPlaced(r, floor.furniture))
    .flatMap((r) => furnish(r, floor.openings, 0, 3000, 0, floor.open_edges))].filter((b) => b.model && b.kind !== "fan" && !b.part);
}

const path = (pts: XY[], close = true) =>
  pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join(" ") + (close ? " Z" : "");
export const ringsPath = (rings: XY[][]) => rings.map((r) => path(r)).join(" ");

/** Text drawn in world units with the Y flip undone, so it reads upright. */
export function WorldText({ x, y, size, children, className, anchor = "middle", rotate = 0 }: {
  x: number; y: number; size: number; children: string; className?: string; anchor?: "start" | "middle" | "end"; rotate?: number;
}) {
  return (
    <text transform={`translate(${x} ${y}) scale(1 -1) rotate(${-rotate})`} fontSize={size} className={className}
      textAnchor={anchor} dominantBaseline="middle">{children}</text>
  );
}

function Dimension({ d, textSize }: { d: DerivedDim; textSize: number }) {
  const [dx, dy] = d.dir;
  const a: XY = [d.p1[0] + dx * d.distance, d.p1[1] + dy * d.distance];
  const b: XY = [d.p2[0] + dx * d.distance, d.p2[1] + dy * d.distance];
  const e1: XY = [d.p1[0] + dx * 100, d.p1[1] + dy * 100];
  const e2: XY = [d.p2[0] + dx * 100, d.p2[1] + dy * 100];
  const ext = 150;
  const t = textSize * 0.45;
  const mx = (a[0] + b[0]) / 2;
  const my = (a[1] + b[1]) / 2;
  let ang = (Math.atan2(b[1] - a[1], b[0] - a[0]) * 180) / Math.PI;
  if (ang > 90 || ang < -90) ang += 180;
  const nx = -Math.sin((ang * Math.PI) / 180);
  const ny = Math.cos((ang * Math.PI) / 180);
  return (
    <g>
      <path className="dim-line" d={`M${e1[0]} ${e1[1]} L${a[0] + dx * ext} ${a[1] + dy * ext} M${e2[0]} ${e2[1]} L${b[0] + dx * ext} ${b[1] + dy * ext} M${a[0]} ${a[1]} L${b[0]} ${b[1]}`} />
      <path className="dim-line" d={`M${a[0] - t} ${a[1] - t} L${a[0] + t} ${a[1] + t} M${b[0] - t} ${b[1] - t} L${b[0] + t} ${b[1] + t}`} />
      <WorldText x={mx + nx * textSize * 0.75} y={my + ny * textSize * 0.75} size={textSize} className="dim-text" rotate={ang}>{d.text}</WorldText>
    </g>
  );
}

export function PlanDrawing({ floor, plot, layers, textScale = 1, setbackRect, site, underlays }: {
  floor: DerivedFloor; plot: XY[]; layers: Layers; textScale?: number; setbackRect?: XY[] | null; site?: Derived["site"]; underlays?: Underlay[];
}) {
  const ts = 180 * textScale;
  return (
    <g>
      {underlays?.map((u, k) => (
        <g key={"u" + k} transform={`translate(${u.offset.x} ${u.offset.y})`} data-testid="underlay">
          <path className="underlay" d={u.lines.map((l) => `M${l[0].toFixed(0)} ${l[1].toFixed(0)}L${l[2].toFixed(0)} ${l[3].toFixed(0)}`).join("")} />
          {u.texts.slice(0, 400).map((t, i) => <WorldText key={i} x={t.x} y={t.y} size={Math.max(t.h, 60)} className="underlay-text" anchor="start" rotate={t.rot}>{t.text}</WorldText>)}
        </g>
      ))}
      {layers.plot && site?.roads.map((r) => r.polygon && (
        <g key={r.id} data-testid={`road-${r.side}`}>
          <path className="road" d={path(r.polygon)} />
          {r.label && r.label_pos && <WorldText x={r.label_pos[0]} y={r.label_pos[1]} size={ts * 1.2} className="road-text" rotate={r.label_angle ?? 0}>{r.label + (r.primary ? " (PRIMARY)" : "")}</WorldText>}
        </g>
      ))}
      {layers.plot && site?.access_points.map((a) => <path key={a.id} className="gate" d={path([a.a, a.b], false)} />)}
      {layers.plot && !site?.access_points.length && site?.works?.parking.gate && <path className="gate" d={path(site.works.parking.gate, false)} />}
      {layers.plot && site?.works?.parking.driveway && <path className="drive-line" d={path(site.works.parking.driveway.polygon)} />}
      {layers.plot && site?.works?.parking.walkway && <path className="drive-line" d={path(site.works.parking.walkway.polygon)} />}
      {layers.plot && site?.trees?.map((t) => (
        <g key={t.id} className={`tree tree-${t.kind}`}>
          <circle cx={t.center[0]} cy={t.center[1]} r={t.canopy * (t.kind === "coconut" ? 0.55 : 0.8)} />
          <circle cx={t.center[0]} cy={t.center[1]} r={t.kind === "mango" ? 200 : 140} className="trunk" />
        </g>
      ))}
      {layers.plot && site?.services?.items.map((sv) => (
        <g key={sv.id} data-testid={`service-${sv.kind}`}>
          <path className={`service service-${sv.kind}`} d={path(sv.polygon, true)} />
          <WorldText x={sv.center[0]} y={sv.center[1] - Math.max(sv.size_x, sv.size_y) / 2 - ts} size={ts * 0.8} className="service-text">{sv.label}</WorldText>
        </g>
      ))}
      {layers.plot && plot.length > 2 && <path className="plot-line" d={path(plot)} />}
      {layers.plot && setbackRect && <path className="setback-line" d={path(setbackRect)} />}
      {layers.areas && floor.rooms.map((r) => r.clear_rings.map((rings, i) => <path key={r.id + i} className="clear-outline" d={ringsPath(rings)} />))}
      {layers.walls && floor.open_edges.map((e, i) => <path key={i} className="open-edge" d={path([e.a, e.b], false)} />)}
      {layers.furniture && <FurnitureSymbols floor={floor} />}
      {layers.walls && floor.wall_rings.map((rings, i) => <path key={i} className="wall-fill" fillRule="evenodd" d={ringsPath(rings)} />)}
      {layers.stairs && floor.rooms.map((r) => r.stair && (
        <g key={r.id + "st"}>
          {[...r.stair.tread_lines, ...r.stair.gap_lines].map((l, i) => <path key={i} className="hair" d={path(l, false)} />)}
          <path className="thin" d={path(r.stair.arrow, false)} />
        </g>
      ))}
      {layers.openings && floor.openings.map((o) => (
        <g key={o.id}>
          {o.door && (
            <>
              <path className="thin" d={path([o.door.hinge, o.door.leaf_end], false)} />
              <path className="hair" d={arc(o.door.hinge, o.door.radius, o.door.start_angle, o.door.end_angle)} />
            </>
          )}
          {o.glass_lines?.map((l, i) => <path key={i} className="thin" d={path(l, false)} />)}
          {o.start && o.end && o.kind !== "opening" && o.inward && (
            <WorldText x={(o.start[0] + o.end[0]) / 2 - o.inward[0] * ((o.thickness ?? 230) / 2 + 220)}
              y={(o.start[1] + o.end[1]) / 2 - o.inward[1] * ((o.thickness ?? 230) / 2 + 220)} size={ts * 0.75} className="room-sub">{o.tag}</WorldText>
          )}
        </g>
      ))}
      {layers.labels && floor.rooms.filter((r) => r.valid).map((r) => (
        <g key={r.id + "lbl"}>
          <WorldText x={r.label_pos[0]} y={r.label_pos[1] + ts * 1.15} size={ts} className="room-text">{r.name.toUpperCase()}</WorldText>
          <WorldText x={r.label_pos[0]} y={r.label_pos[1]} size={ts * 0.78} className="room-sub">{r.label}</WorldText>
          <WorldText x={r.label_pos[0]} y={r.label_pos[1] - ts * 1.0} size={ts * 0.78} className="room-sub">{r.area_label}</WorldText>
        </g>
      ))}
      {layers.mep && <MepSymbols floor={floor} site={site} size={ts} />}
      {layers.dimensions && floor.dimensions.map((d, i) => <Dimension key={i} d={d} textSize={ts * 0.85} />)}
      {floor.annotations.map((a) => <WorldText key={a.id} x={a.position[0]} y={a.position[1]} size={a.height} className="room-text" anchor="start">{a.text}</WorldText>)}
    </g>
  );
}

function arc(c: XY, r: number, a0: number, a1: number): string {
  const p0: XY = [c[0] + r * Math.cos((a0 * Math.PI) / 180), c[1] + r * Math.sin((a0 * Math.PI) / 180)];
  const p1: XY = [c[0] + r * Math.cos((a1 * Math.PI) / 180), c[1] + r * Math.sin((a1 * Math.PI) / 180)];
  const sweep = ((a1 - a0 + 360) % 360) <= 180 ? 1 : 0;
  return `M${p0[0]} ${p0[1]} A${r} ${r} 0 0 ${sweep} ${p1[0]} ${p1[1]}`;
}

/** Static thumbnail of a floor fitted into a box. */
export function PlanThumbnail({ floor, plot, width = 300, height = 150 }: { floor: DerivedFloor; plot: XY[]; width?: number; height?: number }) {
  const pts = plot.length ? plot : floor.rooms.flatMap((r) => r.polygon);
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  const minx = Math.min(...xs), maxx = Math.max(...xs), miny = Math.min(...ys), maxy = Math.max(...ys);
  const s = Math.min((width - 16) / (maxx - minx || 1), (height - 16) / (maxy - miny || 1));
  const tx = width / 2 - ((minx + maxx) / 2) * s;
  const ty = height / 2 + ((miny + maxy) / 2) * s;
  return (
    <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`Thumbnail of ${floor.name}`}>
      <g transform={`matrix(${s} 0 0 ${-s} ${tx} ${ty})`}>
        <PlanDrawing floor={floor} plot={plot} textScale={1.6}
          layers={{ ...{ grid: false, plot: true, walls: true, openings: true, labels: true, dimensions: false, areas: false, stairs: true, furniture: true } }} />
      </g>
    </svg>
  );
}
