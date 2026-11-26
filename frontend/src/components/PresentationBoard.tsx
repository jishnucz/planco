import { useEffect, useState } from "react";
import { useLang } from "../i18n";
import type { Derived, DerivedFloor, Model, XY } from "../types";
import { formatArea, formatLength } from "../units";
import { DEFAULT_LOOK, renderStills, SCHEMES, storedScheme, type Look, type Still } from "./House3D";
import { floorFurniture, symbolLines } from "./PlanDrawing";
import { inRing, segHitsRect } from "../house3d";

// board palette: drawing-sheet paper, ink, Kerala green, laterite
const PAPER = "#ffffff", INK = "#1f1d1b", MUTED = "#665f58", GREEN = "#1f1d1b", LINE = "#e0d9cd";  // the app's warm monochrome
const W = 2000, H = 3000, M = 80;
const STILLS: Still[] = ["hero", "evening", "front", "side", "top", "cutaway"];

/** A client presentation sheet made from the design: renders, furnished plans, facts, palette, key plan. */
export function PresentationBoard({ model, derived, onClose }: { model: Model; derived: Derived; onClose: () => void }) {
  const [, , t] = useLang();
  const [scheme, setScheme] = useState(storedScheme);
  const [stills, setStills] = useState<Record<string, string> | null>(null);
  const [board, setBoard] = useState("");
  const [plans, setPlans] = useState<string[]>([]);
  const [err, setErr] = useState("");
  const look: Look = SCHEMES[scheme]?.look ?? DEFAULT_LOOK;

  useEffect(() => {
    let live = true;
    setStills(null);
    setBoard("");
    renderStills(model, derived, look, STILLS)
      .then(async (s) => {
        if (!live) return;
        setStills(s);
        const out = await composeBoard(model, derived, look, s);
        if (!live) return;
        setBoard(out.board);
        setPlans(out.plans);
      })
      .catch((e) => setErr(`Could not make the images: ${(e as Error).message}`));
    return () => { live = false; };
  }, [scheme]); // eslint-disable-line react-hooks/exhaustive-deps

  const name = (model.project.name || "house").replace(/[^\w-]+/g, "_");
  const save = (url: string, file: string) => { const a = document.createElement("a"); a.href = url; a.download = file; a.click(); };
  const label: Record<string, string> = { hero: t("imgHero"), evening: t("imgEvening"), front: t("imgFront"), side: t("imgSide"), top: t("imgTop"), cutaway: t("imgCutaway") };

  return (
    <div className="board-page" role="dialog" aria-label={t("presentation")}>
      <header className="row board-bar">
        <button className="btn" onClick={onClose}>← {t("back")}</button>
        <strong className="grow">{t("presentation")}</strong>
        <select className="input" value={scheme} aria-label={t("colours")} onChange={(e) => setScheme(Number(e.target.value))} style={{ width: "auto" }}>
          {SCHEMES.map((s, i) => <option key={s.key} value={i}>{t(s.key)}</option>)}
        </select>
        <button className="btn primary" disabled={!board} onClick={() => save(board, `${name}_presentation.png`)}>{t("downloadBoard")}</button>
      </header>
      {err && <div className="notice err" role="alert">{err}</div>}
      <div className="board-body">
        <div className="board-sheet">
          {board ? <img src={board} alt={t("presentation")} /> : <div className="center-screen"><div className="thinking"><i /><i /><i /></div><p className="muted small">{t("makingImages")}</p></div>}
        </div>
        <aside className="board-side col">
          <p className="small muted" style={{ margin: 0 }}>{t("presentationHelp")}</p>
          {stills && STILLS.map((k) => (
            <figure key={k} className="board-thumb">
              <img src={stills[k]} alt={label[k]} />
              <figcaption className="row"><span className="grow small">{label[k]}</span>
                <button className="btn sm" onClick={() => save(stills[k], `${name}_${k}.png`)}>PNG</button></figcaption>
            </figure>
          ))}
          {plans.map((p, i) => (
            <figure key={i} className="board-thumb">
              <img src={p} alt={derived.floors[i]?.name} />
              <figcaption className="row"><span className="grow small">{derived.floors[i]?.name} {t("plan")}</span>
                <button className="btn sm" onClick={() => save(p, `${name}_plan_${i + 1}.png`)}>PNG</button></figcaption>
            </figure>
          ))}
        </aside>
      </div>
    </div>
  );
}

const loadImage = (src: string) => new Promise<HTMLImageElement>((ok, bad) => { const i = new Image(); i.onload = () => ok(i); i.onerror = bad; i.src = src; });

/** Draw an image to cover a box (cropping the overflow), like CSS object-fit: cover. */
function cover(ctx: CanvasRenderingContext2D, img: HTMLImageElement, x: number, y: number, w: number, h: number) {
  const s = Math.max(w / img.width, h / img.height);
  const sw = w / s, sh = h / s;
  ctx.drawImage(img, (img.width - sw) / 2, (img.height - sh) / 2, sw, sh, x, y, w, h);
}

function caption(ctx: CanvasRenderingContext2D, text: string, x: number, y: number) {
  ctx.fillStyle = INK;
  ctx.font = "600 26px Inter, 'Noto Sans Malayalam', sans-serif";
  ctx.fillText(text.toUpperCase(), x, y);
}

/** A floor plan drawn on a canvas: walls, doors, windows, stairs, furniture, room names and sizes, overall dimensions. */
// brochure colours by room use, soft enough to read the walls and furniture over them
// muted architectural tones: the rooms read apart without bright pinks and yellows
// presentation plans like a builder's brochure: warm cream rooms, open porches left white
const ROOM_FILL: Partial<Record<string, string>> = { sitout: "#ffffff", car_porch: "#ffffff" };
const CREAM = "#f8f1da";

export function drawPlan(ctx: CanvasRenderingContext2D, floor: DerivedFloor, units: Model["project"]["display_units"], x: number, y: number, w: number, h: number, colour = false) {
  const pts = floor.footprint_rings.flatMap((r) => r[0]);
  if (!pts.length) return;
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  const minx = Math.min(...xs), maxx = Math.max(...xs), miny = Math.min(...ys), maxy = Math.max(...ys);
  const pad = 70;
  const s = Math.min((w - pad * 2) / (maxx - minx), (h - pad * 2) / (maxy - miny));
  const ox = x + w / 2 - ((minx + maxx) / 2) * s, oy = y + h / 2 + ((miny + maxy) / 2) * s;
  const P = (p: XY): [number, number] => [ox + p[0] * s, oy - p[1] * s];
  const poly = (ring: XY[], close = true) => { ring.forEach((p, i) => (i ? ctx.lineTo(...P(p)) : ctx.moveTo(...P(p)))); if (close) ctx.closePath(); };
  ctx.save();
  for (const r of floor.rooms) {  // floors
    for (const rings of r.clear_rings) { ctx.beginPath(); rings.forEach((ring) => poly(ring)); ctx.fillStyle = colour ? ROOM_FILL[r.type] ?? CREAM : r.type === "sitout" || r.type === "car_porch" ? "#efe7da" : "#ffffff"; ctx.fill("evenodd"); }
  }
  ctx.strokeStyle = "#8d918c"; ctx.lineWidth = 1.4;  // furniture
  for (const b of floorFurniture(floor)) for (const l of symbolLines(b)) { ctx.beginPath(); poly(l.pts, l.closed); ctx.stroke(); }
  ctx.strokeStyle = "#9aa09a"; ctx.lineWidth = 1;  // stairs
  for (const r of floor.rooms) if (r.stair) for (const l of [...r.stair.tread_lines, ...r.stair.gap_lines]) { ctx.beginPath(); poly(l, false); ctx.stroke(); }
  ctx.fillStyle = "#262a28";  // walls
  for (const rings of floor.wall_rings) { ctx.beginPath(); rings.forEach((ring) => poly(ring)); ctx.fill("evenodd"); }
  ctx.strokeStyle = "#262a28"; ctx.lineWidth = 1.6;  // doors and windows
  for (const o of floor.openings) {
    if (o.door) {
      ctx.beginPath(); poly([o.door.hinge, o.door.leaf_end], false); ctx.stroke();
      const [hx, hy] = P(o.door.hinge);
      ctx.beginPath();
      ctx.arc(hx, hy, o.door.radius * s, -(o.door.start_angle * Math.PI) / 180, -(o.door.end_angle * Math.PI) / 180, !(((o.door.end_angle - o.door.start_angle + 360) % 360) <= 180));  // y is flipped on the canvas
      ctx.stroke();
    }
    for (const l of o.glass_lines ?? []) { ctx.beginPath(); poly(l, false); ctx.stroke(); }
  }
  ctx.textAlign = "center";  // labels: bold, underlined name and the size below, sized to sit inside the room clear of its walls
  const F = "Inter, 'Noto Sans Malayalam', sans-serif";
  // what a label should not cover: furniture, stair lines, door leaves and swings (canvas segments)
  const segs: number[][] = [];
  const addLine = (pts: XY[]) => { for (let i = 1; i < pts.length; i++) { const a = P(pts[i - 1]), b = P(pts[i]); segs.push([a[0], a[1], b[0], b[1]]); } };
  for (const b of floorFurniture(floor)) for (const l of symbolLines(b)) addLine(l.closed ? [...l.pts, l.pts[0]] : l.pts);
  for (const r of floor.rooms) if (r.stair) for (const l of [...r.stair.tread_lines, ...r.stair.gap_lines]) addLine(l);
  for (const o of floor.openings) if (o.door) {
    const d = o.door, sweep = (d.end_angle - d.start_angle + 360) % 360, delta = sweep <= 180 ? sweep : sweep - 360;
    addLine([d.hinge, d.leaf_end]);
    addLine(Array.from({ length: 13 }, (_, k) => { const a = ((d.start_angle + (delta * k) / 12) * Math.PI) / 180; return [d.hinge[0] + d.radius * Math.cos(a), d.hinge[1] + d.radius * Math.sin(a)] as XY; }));
  }
  // window and door numbers, as on a drafted plan: windows outside the wall, doors inside the room they open into
  ctx.font = `600 14px ${F}`; ctx.fillStyle = MUTED;
  for (const o of floor.openings) {
    if (!o.tag || !o.start || !o.end || !o.inward || o.kind === "opening") continue;
    const side = o.kind === "door" ? 1 : -1, off = (o.thickness ?? 230) / 2 + 230;
    const [tx, ty] = P([(o.start[0] + o.end[0]) / 2 + o.inward[0] * off * side, (o.start[1] + o.end[1]) / 2 + o.inward[1] * off * side]);
    ctx.fillText(o.tag, tx, ty + 5);
    const w = ctx.measureText(o.tag).width / 2 + 3;  // room names keep clear of the number
    segs.push([tx - w, ty - 9, tx + w, ty - 9], [tx - w, ty + 9, tx + w, ty + 9], [tx - w, ty - 9, tx - w, ty + 9], [tx + w, ty - 9, tx + w, ty + 9]);
  }
  const crossings = (x0: number, y0: number, x1: number, y1: number) => segs.filter((s) => segHitsRect(s, x0, y0, x1, y1)).length;
  for (const r of floor.rooms.filter((q) => q.valid)) {
    const ring = (r.clear_rings[0]?.[0] ?? r.polygon).map((q) => P(q));
    const bx0 = Math.min(...ring.map((q) => q[0])), bx1 = Math.max(...ring.map((q) => q[0]));
    const by0 = Math.min(...ring.map((q) => q[1])), by1 = Math.max(...ring.map((q) => q[1]));
    const bw = bx1 - bx0 - 14, bh = by1 - by0 - 12;
    const fitName = (name: string) => {
      const cut = [...name].reduce((best, ch, i) => (ch === " " && Math.abs(i - name.length / 2) < Math.abs(best - name.length / 2) ? i : best), -99);
      ctx.font = `700 22px ${F}`;
      const sizes = ([[name]] as string[][]).concat(cut > 0 ? [[name.slice(0, cut), name.slice(cut + 1)]] : []).map((lines) => {
        const w = Math.max(...lines.map((l) => ctx.measureText(l).width));
        return { lines, size: Math.min(22, 22 * bw / w, bh / (lines.length * 1.2 + 1.05)) };  // name lines + the size line
      });
      return sizes.length > 1 && sizes[1].size > sizes[0].size * 1.15 ? sizes[1] : sizes[0];
    };
    let { lines, size } = fitName(r.name.toUpperCase());
    if (size < 10 && /\(.+\)/.test(r.name)) ({ lines, size } = fitName(r.name.replace(/\s*\(.+\)\s*/, " ").trim().toUpperCase()));  // "TOILET 2 (ATTACHED)" -> "TOILET 2"
    size = Math.max(size, 7);
    ctx.font = `400 22px ${F}`;
    const dim = Math.max(6, Math.min(size * 0.86, 22 * bw / ctx.measureText(r.label).width));
    const blockH = lines.length * size * 1.2 + dim * 1.05;
    const [lx0, ly0] = P(r.label_pos);
    ctx.font = `700 ${size}px ${F}`;
    const nameW = Math.max(...lines.map((l) => ctx.measureText(l).width));
    ctx.font = `400 ${dim}px ${F}`;
    const blockW = Math.max(nameW, ctx.measureText(r.label).width) + 6;
    // try spots on a grid inside the room: fewest lines crossed, then inside the room's outline, then nearest the usual spot
    let cx = (bx0 + bx1) / 2, cy = (by0 + by1) / 2, best = Infinity;
    const spanX = Math.max(0, bx1 - bx0 - 14 - blockW), spanY = Math.max(0, by1 - by0 - 12 - blockH);
    for (let i = 0; i <= 8; i++) for (let j = 0; j <= 8; j++) {
      const x = bx0 + 7 + blockW / 2 + (spanX * i) / 8, yy = by0 + 6 + blockH / 2 + (spanY * j) / 8;
      const x0 = x - blockW / 2, y0 = yy - blockH / 2, x1 = x + blockW / 2, y1 = yy + blockH / 2;
      const outside = [[x0, y0], [x1, y0], [x0, y1], [x1, y1]].filter(([px, py]) => !inRing([px, py], ring)).length;
      const score = crossings(x0, y0, x1, y1) * 1e6 + outside * 1e5 + Math.hypot(x - lx0, yy - ly0);
      if (score < best) { best = score; cx = x; cy = yy; }
    }
    ctx.font = `700 ${size}px ${F}`;
    let y = cy - blockH / 2 + size;
    ctx.fillStyle = INK; ctx.strokeStyle = INK; ctx.lineWidth = Math.max(1, size / 14);
    const halo = colour ? ROOM_FILL[r.type] ?? CREAM : "#ffffff";  // a thin band of the room's colour keeps furniture lines off the text
    ctx.lineJoin = "round";
    for (const l of lines) {
      ctx.save(); ctx.strokeStyle = halo; ctx.lineWidth = Math.max(3, size / 4); ctx.strokeText(l, cx, y); ctx.restore();
      ctx.fillText(l, cx, y);
      const w = ctx.measureText(l).width;
      ctx.beginPath(); ctx.moveTo(cx - w / 2, y + size * 0.14); ctx.lineTo(cx + w / 2, y + size * 0.14); ctx.stroke();
      y += size * 1.2;
    }
    ctx.font = `400 ${dim}px ${F}`;
    const dy = y - size * 1.2 + dim * 1.25 + 2;
    ctx.save(); ctx.strokeStyle = halo; ctx.lineWidth = Math.max(3, dim / 4); ctx.strokeText(r.label, cx, dy); ctx.restore();
    ctx.fillStyle = MUTED; ctx.fillText(r.label, cx, dy);
  }
  // overall dimensions
  ctx.strokeStyle = MUTED; ctx.fillStyle = MUTED; ctx.lineWidth = 1.2; ctx.font = "19px Inter, 'Noto Sans Malayalam', sans-serif";
  const [ax, ay] = P([minx, maxy]), [bx] = P([maxx, maxy]), [, cy] = P([minx, miny]);
  ctx.beginPath(); ctx.moveTo(ax, ay - 36); ctx.lineTo(bx, ay - 36); ctx.moveTo(ax, ay - 46); ctx.lineTo(ax, ay - 26); ctx.moveTo(bx, ay - 46); ctx.lineTo(bx, ay - 26); ctx.stroke();
  ctx.fillText(formatLength(maxx - minx, units), (ax + bx) / 2, ay - 44);
  ctx.beginPath(); ctx.moveTo(ax - 36, ay); ctx.lineTo(ax - 36, cy); ctx.moveTo(ax - 46, ay); ctx.lineTo(ax - 26, ay); ctx.moveTo(ax - 46, cy); ctx.lineTo(ax - 26, cy); ctx.stroke();
  ctx.save(); ctx.translate(ax - 44, (ay + cy) / 2); ctx.rotate(-Math.PI / 2); ctx.fillText(formatLength(maxy - miny, units), 0, 0); ctx.restore();
  ctx.restore();
}

/** Small line icons for the facts column. */
function icon(ctx: CanvasRenderingContext2D, kind: string, x: number, y: number) {
  ctx.save();
  ctx.strokeStyle = GREEN; ctx.lineWidth = 3; ctx.lineJoin = "round";
  ctx.beginPath();
  if (kind === "plot") { ctx.rect(x, y, 44, 44); ctx.moveTo(x + 8, y + 36); ctx.lineTo(x + 36, y + 8); }
  if (kind === "area") { ctx.moveTo(x, y + 22); ctx.lineTo(x + 22, y + 2); ctx.lineTo(x + 44, y + 22); ctx.moveTo(x + 7, y + 18); ctx.lineTo(x + 7, y + 44); ctx.lineTo(x + 37, y + 44); ctx.lineTo(x + 37, y + 18); }
  if (kind === "bed") { ctx.rect(x, y + 18, 44, 18); ctx.rect(x + 4, y + 8, 14, 10); ctx.moveTo(x, y + 36); ctx.lineTo(x, y + 44); ctx.moveTo(x + 44, y + 36); ctx.lineTo(x + 44, y + 44); }
  if (kind === "bath") { ctx.moveTo(x, y + 20); ctx.lineTo(x + 44, y + 20); ctx.lineTo(x + 40, y + 38); ctx.lineTo(x + 4, y + 38); ctx.closePath(); ctx.moveTo(x + 8, y + 20); ctx.lineTo(x + 8, y + 4); ctx.lineTo(x + 16, y + 4); }
  if (kind === "floors") { ctx.rect(x, y + 4, 44, 16); ctx.rect(x, y + 26, 44, 16); }
  if (kind === "car") { ctx.moveTo(x, y + 34); ctx.lineTo(x, y + 22); ctx.lineTo(x + 10, y + 10); ctx.lineTo(x + 34, y + 10); ctx.lineTo(x + 44, y + 22); ctx.lineTo(x + 44, y + 34); ctx.closePath(); }
  ctx.stroke();
  if (kind === "car") { ctx.beginPath(); ctx.arc(x + 11, y + 36, 5, 0, Math.PI * 2); ctx.arc(x + 33, y + 36, 5, 0, Math.PI * 2); ctx.fillStyle = GREEN; ctx.fill(); }
  ctx.restore();
}

async function composeBoard(model: Model, derived: Derived, look: Look, stills: Record<string, string>): Promise<{ board: string; plans: string[] }> {
  await document.fonts?.ready;
  const units = model.project.display_units;
  const c = document.createElement("canvas");
  c.width = W; c.height = H;
  const ctx = c.getContext("2d")!;
  ctx.fillStyle = PAPER; ctx.fillRect(0, 0, W, H);
  const img: Record<string, HTMLImageElement> = {};
  for (const k of Object.keys(stills)) img[k] = await loadImage(stills[k]);

  // title
  ctx.fillStyle = INK; ctx.textAlign = "left";
  ctx.font = "700 78px Inter, 'Noto Sans Malayalam', sans-serif";
  ctx.fillText(model.project.name || "Residence", M, 150);
  ctx.fillStyle = MUTED; ctx.font = "28px Inter, 'Noto Sans Malayalam', sans-serif";
  const place = [model.plot.local_body_name, model.plot.district].filter(Boolean).join(", ");
  ctx.fillText(`Concept for discussion${place ? ` · ${place}` : ""} · ${new Date().toLocaleDateString("en-IN")}`, M, 200);
  ctx.fillStyle = GREEN; ctx.fillRect(M, 228, 140, 6);

  // facts column
  const rooms = derived.floors.flatMap((f) => f.rooms);
  const plot = derived.plot.boundary;
  const pxs = plot.map((p) => p[0]), pys = plot.map((p) => p[1]);
  const facts: [string, string, string][] = [
    ["plot", "Plot", plot.length ? `${formatLength(Math.max(...pxs) - Math.min(...pxs), units)} × ${formatLength(Math.max(...pys) - Math.min(...pys), units)}` : "–"],
    ["area", "Built-up area", formatArea(derived.totals.builtup, units)],
    ["bed", "Bedrooms", String(rooms.filter((r) => r.type === "bedroom").length)],
    ["bath", "Toilets", String(rooms.filter((r) => r.type === "bath").length)],
    ["floors", "Floors", String(derived.floors.length)],
    ["car", "Parking", rooms.some((r) => r.type === "car_porch") ? "Car porch" : "Open"],
  ];
  facts.forEach(([k, l, v], i) => {
    const fy = 300 + i * 132;
    icon(ctx, k, M, fy);
    ctx.fillStyle = MUTED; ctx.font = "24px Inter, 'Noto Sans Malayalam', sans-serif"; ctx.fillText(l, M + 70, fy + 14);
    ctx.fillStyle = INK; ctx.font = "600 34px Inter, 'Noto Sans Malayalam', sans-serif"; ctx.fillText(v, M + 70, fy + 52);
    if (i < facts.length - 1) { ctx.fillStyle = LINE; ctx.fillRect(M, fy + 92, 400, 2); }
  });
  // hero render
  cover(ctx, img.hero, 560, 270, W - 560 - M, 800);

  // floor plans
  const nf = Math.min(derived.floors.length, 3);
  const pw = (W - 2 * M - (nf - 1) * 40) / nf, py = 1140, ph = 860;
  const plans: string[] = [];
  derived.floors.slice(0, 3).forEach((f, i) => {
    const px = M + i * (pw + 40);
    caption(ctx, `${f.name} plan`, px, py);
    ctx.fillStyle = "#ffffff"; ctx.fillRect(px, py + 20, pw, ph);
    ctx.strokeStyle = LINE; ctx.lineWidth = 2; ctx.strokeRect(px, py + 20, pw, ph);
    drawPlan(ctx, f, units, px, py + 20, pw, ph);
    // the same plan on its own, for sharing
    const pc = document.createElement("canvas");
    pc.width = 1600; pc.height = 1200;
    const p2 = pc.getContext("2d")!;
    p2.fillStyle = "#ffffff"; p2.fillRect(0, 0, 1600, 1200);
    drawPlan(p2, f, units, 0, 40, 1600, 1160);
    p2.fillStyle = INK; p2.font = "600 30px Inter, 'Noto Sans Malayalam', sans-serif"; p2.fillText(`${f.name.toUpperCase()} PLAN`, 40, 50);
    plans.push(pc.toDataURL("image/png"));
  });

  // elevations and views
  const vy = 2080, vh = 400, vw = (W - 2 * M - 80) / 3;
  ([["front", "Front elevation"], ["side", "Side elevation"], ["cutaway", "Inside, roof off"]] as const).forEach(([k, l], i) => {
    const vx = M + i * (vw + 40);
    caption(ctx, l, vx, vy);
    cover(ctx, img[k], vx, vy + 20, vw, vh);
  });

  // palette, key plan, evening view
  const by = 2560;
  caption(ctx, "Materials and colours", M, by);
  const swatches: [string, string][] = [[look.wall, "Walls"], [look.roof, "Roof"], [look.floor, "Floor slab"], ["#e8e2d6", "Vitrified tiles"], ["#b07a4f", "Wood"], ["#7fb3d5", "Glass"]];
  swatches.forEach(([col, l], i) => {
    const sx = M + (i % 3) * 190, sy = by + 30 + Math.floor(i / 3) * 90;
    ctx.fillStyle = col; ctx.beginPath(); ctx.arc(sx + 26, sy + 26, 26, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = LINE; ctx.lineWidth = 2; ctx.stroke();
    ctx.fillStyle = INK; ctx.font = "22px Inter, 'Noto Sans Malayalam', sans-serif"; ctx.fillText(l, sx + 62, sy + 34);
  });
  // key plan: plot, house footprint, road side, north
  const kx = 700, kw = 380, kh = 210;
  caption(ctx, "Key plan", kx, by);
  if (plot.length > 2) {
    const minx = Math.min(...pxs), maxx = Math.max(...pxs), miny = Math.min(...pys), maxy = Math.max(...pys);
    const s = Math.min((kw - 120) / (maxx - minx), (kh - 30) / (maxy - miny));
    const K = (p: XY): [number, number] => [kx + 20 + (p[0] - minx) * s, by + 30 + kh - (p[1] - miny) * s];
    ctx.fillStyle = "#cfdcc0"; ctx.beginPath(); plot.forEach((p, i) => (i ? ctx.lineTo(...K(p)) : ctx.moveTo(...K(p)))); ctx.closePath(); ctx.fill();
    ctx.strokeStyle = GREEN; ctx.lineWidth = 2; ctx.stroke();
    ctx.fillStyle = "#4b524e";
    for (const rings of derived.floors[0]?.footprint_rings ?? []) { ctx.beginPath(); rings[0].forEach((p, i) => (i ? ctx.lineTo(...K(p)) : ctx.moveTo(...K(p)))); ctx.closePath(); ctx.fill(); }
    const nx = kx + kw - 50, ny = by + 70;  // north arrow (plan +y is north)
    ctx.fillStyle = INK; ctx.beginPath(); ctx.moveTo(nx, ny - 34); ctx.lineTo(nx + 14, ny + 10); ctx.lineTo(nx, ny); ctx.lineTo(nx - 14, ny + 10); ctx.closePath(); ctx.fill();
    ctx.font = "600 24px Inter, 'Noto Sans Malayalam', sans-serif"; ctx.textAlign = "center"; ctx.fillText("N", nx, ny + 40); ctx.textAlign = "left";
    ctx.fillStyle = MUTED; ctx.font = "20px Inter, 'Noto Sans Malayalam', sans-serif";
    ctx.fillText(`Road: ${({ S: "south", N: "north", E: "east", W: "west" } as Record<string, string>)[model.plot.road_side ?? ""] ?? "–"}${model.plot.road_width_m ? `, ${model.plot.road_width_m} m` : ""}`, kx + 20, by + kh + 60);
  }
  caption(ctx, "Evening", 1180, by);
  cover(ctx, img.evening, 1180, by + 20, W - 1180 - M, 210);

  // footer
  ctx.fillStyle = LINE; ctx.fillRect(M, H - 110, W - 2 * M, 2);
  ctx.fillStyle = MUTED; ctx.font = "21px Inter, 'Noto Sans Malayalam', sans-serif";
  ctx.fillText("Concept visuals made by PlanCo from the drawing model. Furniture, colours and materials are illustrative.", M, H - 70);
  ctx.fillText("Not a permit drawing: the engineer's checked and signed drawing governs.", M, H - 40);
  return { board: c.toDataURL("image/png"), plans };
}
