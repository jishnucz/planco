import { useEffect, useState } from "react";
import { api, type Design } from "../api";
import { useLang, type Key } from "../i18n";
import type { Derived, Model, ProjectPayload } from "../types";
import { AccountMenu } from "./AccountMenu";
import { DEFAULT_LOOK, renderStills, SCHEMES, storedScheme, storeScheme, type Still } from "./House3D";
import { PlanThumb } from "./PlanThumb";
import { drawPlan } from "./PresentationBoard";
import { FLOOR_ML } from "./Gallery";

const VIEWS: [Still, Key][] = [["hero", "picHero"], ["corner", "picCorner"], ["rear", "picRear"], ["front", "picFront"], ["back", "picBack"],
  ["left", "picLeft"], ["side", "picRight"], ["top", "picTop"], ["evening", "picEvening"]];
const LINES: [Still, Key][] = [["line-front", "elevFront"], ["line-back", "elevRear"], ["line-side", "elevRight"], ["line-left", "elevLeft"]];
const go = (hash: string) => { window.location.hash = hash; };

/** A tool of its own: pictures of a house from every side, made from a plan (one of mine, a plan on paper, or a sample). */
export function HousePictures({ projectId }: { projectId: string | null }) {
  const [, , t] = useLang();
  return (
    <div className="brand dash pics" style={{ minHeight: "100vh" }}>
      <header className="dash-top">
        <div className="dash-top-in">
          <button className="btn ghost" onClick={() => go(projectId ? "#/pictures" : "#/")}>← {projectId ? t("picChoose") : t("back")}</button>
          <strong className="grow">{t("picTool")}</strong>
          <AccountMenu />
        </div>
      </header>
      {projectId ? <Pictures key={projectId} projectId={projectId} /> : <Choose />}
    </div>
  );
}

function Choose() {
  const [, , t] = useLang();
  const [rows, setRows] = useState<Awaited<ReturnType<typeof api.projects>> | null>(null);
  const [designs, setDesigns] = useState<Design[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => {
    api.projects().then(setRows).catch((e) => setErr(e.message));
    api.designs(4).then(setDesigns).catch(() => undefined);
  }, []);
  const make = async (fn: () => Promise<{ id: string }>, hash: (id: string) => string) => {
    setBusy(true);
    try { go(hash((await fn()).id)); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <main className="pics-choose">
      <section className="page-hero pics-hero"><h1>{t("picTool")}</h1><p>{t("picToolLead")}</p></section>
      {err && <div className="notice err" role="alert">{err}</div>}
      <section className="card col">
        <h2>{t("picFromMine")}</h2>
        {rows && !rows.length && <p className="small muted" style={{ margin: 0 }}>{t("picNoPlans")}</p>}
        <div className="pics-plans">
          {(rows ?? []).slice(0, 24).map((p) => (
            <button key={p.id} className="pics-plan" onClick={() => go(`#/pictures/${p.id}`)}>
              <PlanThumb id={p.id} revision={p.revision} />
              <span className="small">{p.name}</span>
            </button>
          ))}
        </div>
      </section>
      <div className="pics-two">
        <section className="card col">
          <h2>{t("picFromPaper")}</h2>
          <p className="small muted" style={{ margin: 0 }}>{t("picFromPaperHelp")}</p>
          <button className="btn primary easy-big" disabled={busy} onClick={() => void make(() => api.createProject("House pictures", false), (id) => `#/p/${id}`)}>{t("picUpload")}</button>
        </section>
        <section className="card col">
          <h2>{t("picSample")}</h2>
          {designs.map((d) => (
            <button key={d.id} className="btn" disabled={busy} onClick={() => void make(() => api.createProject(d.title, false, "IN-KL", d.id), (id) => `#/pictures/${id}`)}>{d.title}</button>
          ))}
        </section>
      </div>
    </main>
  );
}

type AiStyle = "day" | "evening" | "monsoon";

function Pictures({ projectId }: { projectId: string }) {
  const [lang, , t] = useLang();
  const [aiMsg, setAiMsg] = useState("");
  const [data, setData] = useState<ProjectPayload | null>(null);
  const [aiOn, setAiOn] = useState(false);
  const [style, setStyle] = useState<AiStyle>("day");
  const [ai, setAi] = useState<Record<string, string>>({});  // view -> AI picture (data URL)
  const [showAi, setShowAi] = useState<Record<string, boolean>>({});
  const [aiBusy, setAiBusy] = useState<string | null>(null);
  const [wide, setWide] = useState<Record<string, string>>({});
  useEffect(() => { api.health().then((h) => setAiOn(!!h.ai_pictures)).catch(() => undefined); }, []);
  const [scheme, setScheme] = useState(storedScheme);
  const [stills, setStills] = useState<Record<string, string> | null>(null);
  const [sheet, setSheet] = useState("");
  const [lines, setLines] = useState<[string, string, string][]>([]);  // [key, title, PNG data URL]
  const [err, setErr] = useState("");
  useEffect(() => { api.project(projectId).then(setData).catch((e) => setErr(e.message)); }, [projectId]);
  const hasHouse = !!data?.model.building.floors.some((f) => f.rooms.length);
  useEffect(() => {
    if (!data || !hasHouse) return;
    let live = true;
    setStills(null);
    setSheet("");
    setLines([]);
    renderStills(data.model, data.analysis.derived, SCHEMES[scheme]?.look ?? DEFAULT_LOOK, VIEWS.map(([k]) => k))
      .then(async (s) => {
        if (!live) return;
        setStills(s);
        // the sheet's two big pictures are rendered at the panel's own shape, so nothing of the house is cropped
        const w = await renderStills(data.model, data.analysis.derived, SCHEMES[scheme]?.look ?? DEFAULT_LOOK, ["hero"], HERO);
        if (!live) return;
        setWide(w);
        setAi({});
        const sh = await pictureSheet(data.model, data.analysis.derived, { ...s, wide_hero: w.hero }, t, false, lang);
        if (!live) return;
        setSheet(sh);
        const el = await renderStills(data.model, data.analysis.derived, SCHEMES[scheme]?.look ?? DEFAULT_LOOK, LINES.map(([k]) => k), [2000, 1250]);
        if (live) setLines(await lineDrawings(data.model, data.analysis.derived, el, t, lang));
      })
      .catch(() => setErr(t("picFailed")));
    return () => { live = false; };
  }, [data, scheme]);  // eslint-disable-line react-hooks/exhaustive-deps

  const name = (data?.model.project.name || "house").replace(/[^\w-]+/g, "_");
  // a lifelike version of one picture; when both large pictures have one, the sheet uses them (and says so)
  const makeAi = async (k: string) => {
    if (!stills || !data) return;
    setAiBusy(k);
    setErr("");
    try {
      const r = await api.aiPicture(projectId, wide[k] ?? stills[k], style);  // the brochure's picture: send the one at its shape
      const next = { ...ai, [k]: r.image };
      setAi(next);
      setShowAi({ ...showAi, [k]: true });
      if (next.hero) setSheet(await pictureSheet(data.model, data.analysis.derived, { ...stills, wide_hero: next.hero }, t, true, lang));
    } catch (e) {
      const msg = (e as Error).message;
      // no allowance on the account (billing / credits): say it once and stop offering the button
      if (/billing|credits|allowance/i.test(msg)) { setAiOn(false); setAiMsg(msg); } else setErr(msg);
    } finally { setAiBusy(null); }
  };
  const save = (url: string, file: string) => { const a = document.createElement("a"); a.href = url; a.download = file; a.click(); };
  if (!data) return <main className="pics-main">{err ? <div className="notice err" role="alert">{err}</div> : <div className="thinking"><i /><i /><i /></div>}</main>;
  return (
    <main className="pics-main">
      <div className="row pics-bar">
        <h2 className="grow" style={{ margin: 0 }}>{data.model.project.name}</h2>
        <label className="field small">{t("colours")}
          <select className="input" value={scheme} onChange={(e) => { const i = Number(e.target.value); setScheme(i); storeScheme(i); }}>
            {SCHEMES.map((s, i) => <option key={s.key} value={i}>{t(s.key)}</option>)}
          </select></label>
        {aiOn && (
          <label className="field small">{t("aiStyle")}
            <select className="input" value={style} onChange={(e) => setStyle(e.target.value as AiStyle)}>
              <option value="day">{t("aiDay")}</option><option value="evening">{t("aiEvening")}</option><option value="monsoon">{t("aiMonsoon")}</option>
            </select></label>
        )}
        <button className="btn" onClick={() => go(`#/p/${projectId}`)}>{t("picOpenPlan")}</button>
        <button className="btn primary" disabled={!sheet} onClick={() => save(sheet, `${name}_brochure.png`)}>{t("picSheet")}</button>
      </div>
      {err && <div className="notice err" role="alert">{err}</div>}
      {!hasHouse ? <div className="notice">{t("picNoRooms")}</div> : !stills ? (
        <div className="pics-wait"><div className="thinking"><i /><i /><i /></div><p className="small muted">{t("picMaking")}</p></div>
      ) : (
        <>
          {sheet && <img className="pics-sheet" src={sheet} alt={t("picTool")} data-testid="pics-sheet" />}
          <section className="card flat col pics-ai">
            <strong>{t("aiLook")}</strong>
            <p className="small muted" style={{ margin: 0 }}>{aiOn ? t("aiLookHelp") : aiMsg || t("aiOff")}</p>
          </section>
          <div className="pics-grid">
            {VIEWS.map(([k, label]) => (
              <figure key={k} className="pics-view" data-testid={`pic-${k}`}>
                <div className="pics-img">
                  <img src={ai[k] && showAi[k] ? ai[k] : stills[k]} alt={t(label)} loading="lazy" />
                  {ai[k] && showAi[k] && <span className="pics-badge">{t("aiBadge")}</span>}
                  {aiBusy === k && <div className="pics-busy"><div className="thinking"><i /><i /><i /></div><span className="small">{t("aiMaking")}</span></div>}
                </div>
                <figcaption className="col" style={{ gap: 6 }}>
                  <div className="row"><span className="grow small">{t(label)}</span>
                    <button className="btn sm" onClick={() => save(ai[k] && showAi[k] ? ai[k] : stills[k], `${name}_${k}${ai[k] && showAi[k] ? "_ai" : ""}.png`)}>{t("picSave")}</button></div>
                  {aiOn && k !== "top" && (ai[k]
                    ? <button className="btn sm ghost" onClick={() => setShowAi({ ...showAi, [k]: !showAi[k] })}>{t(showAi[k] ? "aiShowPlan" : "aiShowAi")}</button>
                    : <button className="btn sm" disabled={!!aiBusy} onClick={() => void makeAi(k)}>✨ {t("aiMake")}</button>)}
                </figcaption>
              </figure>
            ))}
          </div>
          {lines.length > 0 && (
            <section className="card flat col pics-lines" data-testid="pics-lines">
              <strong>{t("lineTitle")}</strong>
              <p className="small muted" style={{ margin: 0 }}>{t("lineHelp")}</p>
              <div className="pics-grid">
                {lines.map(([k, title, url]) => (
                  <figure key={k} className="pics-view" data-testid={`line-${k}`}>
                    <div className="pics-img"><img src={url} alt={title} loading="lazy" /></div>
                    <figcaption className="row"><span className="grow small">{title}</span>
                      <button className="btn sm" onClick={() => save(url, `${name}_${k}.png`)}>{t("picSave")}</button></figcaption>
                  </figure>
                ))}
              </div>
            </section>
          )}
          <p className="tiny muted">{t("picNote")}</p>
        </>
      )}
    </main>
  );
}

const loadImg = (src: string) => new Promise<HTMLImageElement>((ok, bad) => { const i = new Image(); i.onload = () => ok(i); i.onerror = bad; i.src = src; });

/** Clean drawings for clients and printing: each floor plan and the four elevations, titled like a drafted sheet. */
async function lineDrawings(model: Model, derived: Derived, el: Record<string, string>, t: (k: Key) => string, lang: string): Promise<[string, string, string][]> {
  const FONT = "Inter, 'Noto Sans Malayalam', 'Nirmala UI', sans-serif", W = 2000, H = 1400, DRAW_H = 1250;
  await document.fonts.load(`700 40px Inter`).catch(() => undefined);
  const sheet = (title: string, draw: (g: CanvasRenderingContext2D) => void) => {
    const c = document.createElement("canvas");
    c.width = W; c.height = H;
    const g = c.getContext("2d")!;
    g.fillStyle = "#ffffff"; g.fillRect(0, 0, W, H);
    draw(g);
    g.textAlign = "center"; g.fillStyle = "#1f1d1b"; g.strokeStyle = "#1f1d1b"; g.font = `700 40px ${FONT}`;
    const text = title.toUpperCase(), tw = g.measureText(text).width;
    g.fillText(text, W / 2, H - 88);
    g.lineWidth = 3; g.beginPath(); g.moveTo(W / 2 - tw / 2, H - 76); g.lineTo(W / 2 + tw / 2, H - 76); g.stroke();
    g.font = `400 22px ${FONT}`; g.fillStyle = "#665f58";
    g.fillText(`${model.project.name || "House"} \u00b7 ${t("lineNote")}`, W / 2, H - 36);
    return c.toDataURL("image/png");
  };
  const out: [string, string, string][] = [];
  derived.floors.forEach((f, i) => {
    const fname = model.building.floors[i]?.name ?? f.floor_id;
    const title = `${lang === "ml" ? FLOOR_ML[fname] ?? fname : fname} ${t("planWord")}`;
    out.push([`plan-${i}`, title, sheet(title, (g) => drawPlan(g, f, model.project.display_units, 40, 30, W - 80, DRAW_H - 30, true))]);
  });
  for (const [k, key] of LINES) {
    if (!el[k]) continue;
    const img = await loadImg(el[k]);
    const s = Math.min(W / img.width, DRAW_H / img.height);
    out.push([k, t(key), sheet(t(key), (g) => g.drawImage(img, (W - img.width * s) / 2, (DRAW_H - img.height * s) / 2, img.width * s, img.height * s))]);
  }
  return out;
}

const BRO_W = 2000, BRO_H = 2860;
const HERO: [number, number] = [1800, 1300];  // the brochure's picture, rendered at its own shape (nothing cropped)

/** A brochure page: the house in figures beside a large picture, plans of every floor with furniture, the four sides, and
 *  what the drawing set contains. Calm colours (white, greys, one blue line), the app's own fonts, every line fitted. */
async function pictureSheet(model: Model, derived: Derived, s: Record<string, string>, t: (k: Key) => string, aiUsed: boolean, lang: string): Promise<string> {
  const FONT = "Inter, 'Noto Sans Malayalam', 'Nirmala UI', sans-serif";
  await Promise.all(["400", "600", "700"].map((w) => document.fonts.load(`${w} 32px Inter`).catch(() => undefined)));
  if (lang === "ml") await document.fonts.load("600 32px 'Noto Sans Malayalam'", "മ").catch(() => undefined);
  const c = document.createElement("canvas");
  c.width = BRO_W; c.height = BRO_H;
  const g = c.getContext("2d")!;
  const M = 64, INK = "#1f1d1b", MUTED = "#665f58", LINE = "#e8e3da", SOFT = "#f3f0ea", ACCENT = "#1f1d1b";  // the app's warm monochrome
  const ml = lang === "ml";
  g.fillStyle = "#ffffff"; g.fillRect(0, 0, BRO_W, BRO_H);
  const font = (weight: number, px: number) => `${weight} ${px}px ${FONT}`;
  /** one line, made smaller until it fits `maxW` */
  const fit = (str: string, x: number, y: number, maxW: number, weight: number, px: number, color = INK, align: CanvasTextAlign = "left") => {
    let size = px;
    g.font = font(weight, size);
    while (size > 12 && g.measureText(str).width > maxW) { size -= 1; g.font = font(weight, size); }
    g.fillStyle = color; g.textAlign = align; g.fillText(str, x, y); g.textAlign = "left";
  };
  /** wrapped on spaces within `maxW`; returns the y below the last line */
  const wrap = (str: string, x: number, y: number, maxW: number, weight: number, px: number, color = INK, lh = 1.4) => {
    g.font = font(weight, px); g.fillStyle = color;
    let line = "";
    for (const word of str.split(" ")) {
      const next = line ? `${line} ${word}` : word;
      if (line && g.measureText(next).width > maxW) { g.fillText(line, x, y); y += px * lh; line = word; } else line = next;
    }
    if (line) { g.fillText(line, x, y); y += px * lh; }
    return y;
  };
  const picture = (img: HTMLImageElement, x: number, y: number, w: number, h: number) => {
    const k = Math.min(w / img.width, h / img.height), iw = img.width * k, ih = img.height * k;  // whole picture, never cropped
    g.save(); g.beginPath(); g.roundRect(x, y, w, h, 18); g.clip();
    g.fillStyle = SOFT; g.fillRect(x, y, w, h);
    g.drawImage(img, x + (w - iw) / 2, y + (h - ih) / 2, iw, ih);
    g.restore();
  };
  // the house in figures
  const floors = model.building.floors.length;
  const rooms = derived.floors.flatMap((f) => f.rooms.filter((r) => r.valid));
  const count = (...types: string[]) => rooms.filter((r) => types.includes(r.type)).length;
  const beds = count("bedroom"), baths = count("bath");
  const fp = derived.floors[0]?.footprint_rings.flatMap((r) => r[0]) ?? [];
  const fw = fp.length ? (Math.max(...fp.map((q) => q[0])) - Math.min(...fp.map((q) => q[0]))) / 1000 : 0;
  const fl = fp.length ? (Math.max(...fp.map((q) => q[1])) - Math.min(...fp.map((q) => q[1]))) / 1000 : 0;
  const plot = derived.plot.boundary;
  const pw = plot.length ? (Math.max(...plot.map((q) => q[0])) - Math.min(...plot.map((q) => q[0]))) / 1000 : 0;
  const pl = plot.length ? (Math.max(...plot.map((q) => q[1])) - Math.min(...plot.map((q) => q[1]))) / 1000 : 0;
  const m2 = derived.totals.builtup / 1e6, sqft = m2 * 10.7639;
  const ft = (m: number) => Math.round(m / 0.3048);
  const kind = floors > 1 ? (ml ? "രണ്ട് നില വീട്" : "Two-storey house") : (ml ? "ഒറ്റ നില വീട്" : "Single-storey house");
  const extras = [count("sitout") && (ml ? "സിറ്റൗട്ട്" : "sit-out"), count("car_porch") && (ml ? "കാർ പോർച്ച്" : "car porch"),
    count("staircase") && (ml ? "കോണിപ്പടി" : "stair")].filter(Boolean);
  // header: the project's name, what it is in one line, and one thin blue rule
  fit(model.project.name, M, 118, BRO_W - 2 * M, 700, 68);
  const summary = [kind, ml ? `${beds} കിടപ്പുമുറി` : `${beds} bedroom${beds === 1 ? "" : "s"}`,
    ml ? `${baths} ടോയ്‌ലറ്റ്` : `${baths} toilet${baths === 1 ? "" : "s"}`, ...extras,
    ml ? `${Math.round(sqft).toLocaleString("en-IN")} ചതുരശ്ര അടി` : `${Math.round(sqft).toLocaleString("en-IN")} sq ft`].join(", ");
  fit(summary, M, 176, BRO_W - 2 * M, 400, 34, MUTED);
  g.fillStyle = ACCENT; g.fillRect(M, 210, 120, 5);
  g.fillStyle = LINE; g.fillRect(M + 120, 212, BRO_W - 2 * M - 120, 1);
  // the house in figures (left) and the picture (right)
  const top = 262, tblW = 640, picX = M + tblW + 40, picW = BRO_W - picX - M, picH = picW * HERO[1] / HERO[0];
  const rows: [string, string][] = [
    [ml ? "കിടപ്പുമുറി" : "Bedrooms", `${beds}`],
    [ml ? "ടോയ്‌ലറ്റ് / കുളിമുറി" : "Toilets / baths", `${baths}`],
    [ml ? "ലിവിംഗ് + ഡൈനിംഗ്" : "Living + dining", `${count("living")} + ${count("dining")}`],
    [ml ? "അടുക്കള / വർക്ക് ഏരിയ" : "Kitchen / work area", `${count("kitchen")} / ${count("work_area")}`],
    [ml ? "സിറ്റൗട്ട്" : "Sit-out", `${count("sitout")}`],
    [ml ? "കാർ പോർച്ച്" : "Car porch", `${count("car_porch")}`],
    [ml ? "നിലകൾ" : "Floors", `${floors}`],
    [ml ? "കെട്ടിടം (വീതി × നീളം)" : "Building W × L", `${fw.toFixed(1)} × ${fl.toFixed(1)} m (${ft(fw)} × ${ft(fl)} ft)`],
    [ml ? "പ്ലോട്ട്" : "Plot", pw ? `${pw.toFixed(1)} × ${pl.toFixed(1)} m (${ft(pw)} × ${ft(pl)} ft)` : "-"],
  ];
  fit(ml ? "വീടിന്റെ വിവരം" : "House in figures", M, top + 30, tblW, 700, 32);
  const rowH = (picH - 170) / rows.length;
  rows.forEach(([k, v], i) => {
    const y = top + 56 + i * rowH;
    if (i % 2 === 0) { g.fillStyle = SOFT; g.fillRect(M, y, tblW, rowH); }
    g.fillStyle = LINE; g.fillRect(M, y + rowH - 1, tblW, 1);
    fit(k, M + 18, y + rowH / 2 + 10, tblW * 0.5, 400, 27, MUTED);
    fit(v, M + tblW - 18, y + rowH / 2 + 10, tblW * 0.46, 600, 27, INK, "right");
  });
  const ty = top + 56 + rows.length * rowH + 58;
  fit(`${ml ? "ആകെ വിസ്തീർണം" : "Total area"}: ${m2.toFixed(0)} m² (${Math.round(sqft).toLocaleString("en-IN")} sq ft)`, M, ty, tblW, 700, 32);
  const hero = await loadImg(s.wide_hero ?? s.hero);
  picture(hero, picX, top, picW, picH);
  if (aiUsed) {
    g.fillStyle = "rgba(255,255,255,0.92)"; g.beginPath(); g.roundRect(picX + 18, top + 18, 300, 46, 10); g.fill();
    fit(t("aiBadge"), picX + 36, top + 50, 266, 600, 24, INK);
  }
  // plans of every floor
  const planTop = top + picH + 56, planH = 1080;
  g.strokeStyle = LINE; g.lineWidth = 2; g.beginPath(); g.roundRect(M, planTop, BRO_W - 2 * M, planH, 18); g.stroke();
  const each = (BRO_W - 2 * M) / Math.max(1, derived.floors.length);
  const FLOOR_ML: Record<string, string> = { "Ground Floor": "താഴത്തെ നില", "First Floor": "ഒന്നാം നില", "Second Floor": "രണ്ടാം നില" };
  // a north arrow in the plan panel's corner, turned by the plan's own north (clockwise from sheet up)
  const ax = BRO_W - M - 56, ay = planTop + 70, na = ((model.plot.north_angle_deg ?? 0) * Math.PI) / 180;
  g.save(); g.translate(ax, ay); g.rotate(na);
  g.strokeStyle = INK; g.lineWidth = 2; g.beginPath(); g.arc(0, 0, 26, 0, Math.PI * 2); g.stroke();
  g.fillStyle = INK; g.beginPath(); g.moveTo(0, -22); g.lineTo(9, 10); g.lineTo(0, 4); g.lineTo(-9, 10); g.closePath(); g.fill();
  g.restore();
  fit("N", ax, ay - 36, 30, 700, 22, INK, "center");
  derived.floors.forEach((f, i) => {
    drawPlan(g, f, model.project.display_units, M + i * each + 10, planTop + 64, each - 20, planH - 84, true);
    fit((ml && FLOOR_ML[f.name]) || f.name, M + i * each + each / 2, planTop + 50, each - 40, 600, 28, MUTED, "center");
  });
  // the four sides
  const sidesTop = planTop + planH + 40, gap = 24, sw = (BRO_W - 2 * M - 3 * gap) / 4, sh = sw * 10 / 16;
  const sides: [Still, Key][] = [["front", "picFront"], ["back", "picBack"], ["left", "picLeft"], ["side", "picRight"]];
  for (const [i, [k, label]] of sides.entries()) {
    picture(await loadImg(s[k]), M + i * (sw + gap), sidesTop, sw, sh);
    fit(t(label), M + i * (sw + gap), sidesTop + sh + 36, sw, 600, 24, MUTED);
  }
  // what the drawing set contains, and the honest note: a light band at the foot of the page
  const fy = sidesTop + sh + 76;
  g.fillStyle = SOFT; g.fillRect(0, fy, BRO_W, BRO_H - fy);
  g.fillStyle = LINE; g.fillRect(0, fy, BRO_W, 1);
  const set = ml ? `ഡ്രോയിംഗ് സെറ്റ്: നില പ്ലാനുകൾ (${floors}), മുൻ എലിവേഷൻ, സെക്ഷൻ A-A, സൈറ്റ് പ്ലാൻ 1:200, കീ പ്ലാൻ, സ്പെസിഫിക്കേഷൻ, വിസ്തീർണ പട്ടിക, DXF, 3D മോഡൽ`
    : `Drawing set: floor plans (${floors}), front elevation, section A-A, site plan 1:200, key plan, specification, area statement, DXF, 3D model`;
  const ny = wrap(set, M, fy + 52, BRO_W - 2 * M, 600, 25, INK);
  wrap(aiUsed ? `${t("aiSheetNote")} ${t("picNote")}` : t("picNote"), M, ny + 6, BRO_W - 2 * M, 400, 21, MUTED);
  return c.toDataURL("image/png");
}
