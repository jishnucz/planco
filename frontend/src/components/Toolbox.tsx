import { useEffect, useState } from "react";
import { useLang } from "../i18n";
import { area, concrete, dailyNeed, FT, ftInToM, masonry, MIXES, mToFtIn, paint, plaster, schedule, steelKg, tankLitres, tiles, type Mix, type StageKey } from "../toolbox";
import { AccountMenu } from "./AccountMenu";

// the toolbox's own words, English and Malayalam
const W = {
  title: ["Contractor's toolbox", "കോൺട്രാക്ടറുടെ ടൂൾബോക്സ്"],
  lead: ["Quick site calculations. Rules of thumb only: the engineer confirms quantities before you order.", "സൈറ്റിലെ പെട്ടെന്നുള്ള കണക്കുകൂട്ടലുകൾ. ഏകദേശ കണക്ക് മാത്രം: ഓർഡർ ചെയ്യുന്നതിന് മുമ്പ് എഞ്ചിനീയർ ഉറപ്പാക്കണം."],
  back: ["← My house plans", "← എന്റെ പ്ലാനുകൾ"],
  units: ["Feet and metres", "അടിയും മീറ്ററും"], feet: ["Feet", "അടി"], inches: ["Inches", "ഇഞ്ച്"], metres: ["Metres", "മീറ്റർ"],
  plot: ["Plot area and cents", "പ്ലോട്ട് വിസ്തീർണവും സെന്റും"], length: ["Length", "നീളം"], width: ["Width", "വീതി"], unit: ["Unit", "യൂണിറ്റ്"],
  concrete: ["Concrete (cement, sand, metal)", "കോൺക്രീറ്റ് (സിമന്റ്, മണൽ, മെറ്റൽ)"], thick: ["Thickness", "കനം"], mix: ["Mix", "മിശ്രിതം"],
  bags: ["cement bags", "സിമന്റ് ചാക്ക്"], sand: ["sand", "മണൽ"], metal: ["metal (20 mm)", "മെറ്റൽ (20 mm)"],
  wall: ["Bricks and blocks for a wall", "ഭിത്തിക്ക് ഇഷ്ടിക / കട്ട"], height: ["Height", "ഉയരം"], kind: ["Unit", "ഇനം"],
  units_n: ["pieces (with 5% breakage)", "എണ്ണം (5% പൊട്ടൽ ഉൾപ്പെടെ)"], mortar: ["mortar 1:6", "മോർട്ടാർ 1:6"],
  plaster: ["Plastering", "പ്ലാസ്റ്ററിംഗ്"], areaM2: ["Area (m²)", "വിസ്തീർണം (m²)"], mm: ["Thickness (mm)", "കനം (mm)"],
  paint: ["Paint", "പെയിന്റ്"], coats: ["Coats", "കോട്ട്"], cover: ["m² per litre per coat (see the tin)", "ഒരു ലിറ്റർ / കോട്ട് m² (ടിന്നിൽ നോക്കുക)"], litres: ["litres", "ലിറ്റർ"],
  steel: ["Steel bar weight", "കമ്പിയുടെ തൂക്കം"], dia: ["Diameter (mm)", "വ്യാസം (mm)"], lengthM: ["Total length (m)", "ആകെ നീളം (m)"],
  tiles: ["Tiles", "ടൈൽ"], tile: ["Tile size (mm)", "ടൈൽ വലിപ്പം (mm)"], perBox: ["Tiles per box", "ഒരു പെട്ടിയിൽ"], tilesN: ["tiles (with 5% for cutting)", "ടൈൽ (മുറിക്കാൻ 5% ഉൾപ്പെടെ)"], boxes: ["boxes", "പെട്ടി"],
  water: ["Water tank", "വാട്ടർ ടാങ്ക്"], people: ["People in the house", "വീട്ടിലെ ആളുകൾ"], tankSize: ["Tank inside size L × B × H (m)", "ടാങ്കിന്റെ ഉൾവലിപ്പം L × B × H (m)"],
  holds: ["the tank holds", "ടാങ്കിൽ കൊള്ളുന്നത്"], need: ["a day's need (135 L per person, IS 1172)", "ഒരു ദിവസത്തെ ആവശ്യം (ഒരാൾക്ക് 135 L, IS 1172)"],
  days: ["days of water", "ദിവസത്തെ വെള്ളം"],
  rule: ["Rule of thumb", "ഏകദേശ കണക്ക്"],
  plan: ["Building schedule", "പണിയുടെ സമയക്രമം"], sqft: ["Total built-up (sq ft)", "ആകെ വിസ്തീർണം (ചതുരശ്ര അടി)"], floorsN: ["Floors", "നിലകൾ"],
  start: ["Start date", "തുടങ്ങുന്ന തീയതി"], weeksN: ["weeks", "ആഴ്ച"], about: ["about", "ഏകദേശം"], months: ["months", "മാസം"], finish: ["finish", "പണി തീരുന്നത്"],
  monsoon: ["monsoon: expect delays", "മഴക്കാലം: വൈകാം"],
  planNote: ["Planning guide only: labour, rain, materials and money set the real pace.", "ആസൂത്രണത്തിനുള്ള ഏകദേശ കണക്ക് മാത്രം: പണിക്കാർ, മഴ, സാമഗ്രികൾ, പണം എന്നിവയാണ് യഥാർത്ഥ വേഗം നിശ്ചയിക്കുന്നത്."],
  setout: ["Site clearing and setting out", "സ്ഥലം വൃത്തിയാക്കലും കുറ്റിയടിക്കലും"], foundation: ["Foundation and plinth", "അടിത്തറയും പ്ലിന്തും"],
  walls: ["Walls up to the roof", "മേൽക്കൂര വരെ ഭിത്തി"], slab: ["Roof slab (concrete and curing)", "മേൽക്കൂര വാർക്ക (വാർക്കലും നനയ്ക്കലും)"],
  conduits: ["Wiring and plumbing pipes", "വയറിംഗ്, പ്ലംബിംഗ് പൈപ്പുകൾ"], plaster_s: ["Plastering", "തേപ്പ്"], floor: ["Flooring and tiling", "ഫ്ലോറിംഗും ടൈലിംഗും"],
  joinery: ["Doors and windows", "വാതിലുകളും ജനലുകളും"], paint_s: ["Painting", "പെയിന്റിംഗ്"], fittings: ["Fittings and handover", "ഫിറ്റിംഗുകളും കൈമാറ്റവും"],
} as const;

const n = (v: string) => { const x = Number(v.replace(",", ".")); return Number.isFinite(x) && x > 0 ? x : 0; };
const f = (v: number, d = 2) => v.toLocaleString("en-IN", { maximumFractionDigits: d });

/** A tool of its own: the calculations a contractor does on site, in feet or metres, English or Malayalam. */
export function Toolbox() {
  const [lang] = useLang();
  const w = (k: keyof typeof W) => W[k][lang === "ml" ? 1 : 0];
  const [ft, setFt] = useState("10"), [inch, setInch] = useState("0"), [m, setM] = useState("");
  const [pl, setPl] = useState("40"), [pw, setPw] = useState("60"), [pu, setPu] = useState<"ft" | "m">("ft");
  const [cl, setCl] = useState("3"), [cb, setCb] = useState("3"), [ct, setCt] = useState("0.12"), [mix, setMix] = useState<Mix>("M20");
  const [wl, setWl] = useState("10"), [wh, setWh] = useState("3"), [unit, setUnit] = useState("laterite");
  const [pa, setPa] = useState("100"), [pt, setPt] = useState("12");
  const [paA, setPaA] = useState("100"), [coats, setCoats] = useState("2"), [cov, setCov] = useState("10");
  const [dia, setDia] = useState("12"), [sl, setSl] = useState("12");
  const [ta, setTa] = useState("20"), [tw, setTw] = useState("600"), [th, setTh] = useState("600"), [box, setBox] = useState("4");
  const [sq, setSq] = useState("1500"), [nf, setNf] = useState("1"), [start, setStart] = useState(() => new Date().toISOString().slice(0, 10));
  const [ppl, setPpl] = useState("5"), [tl, setTl] = useState("1"), [tb, setTb] = useState("1"), [tH, setTH] = useState("1");
  // laterite stone 30x20x15 cm laid 20 cm thick; solid block 40x20x20 laid 20 cm; brick 19x9x9 laid 23 cm (one brick)
  const UNITS: Record<string, { label: [string, string]; size: [number, number, number]; thick: number }> = {
    laterite: { label: ["Laterite stone 30×20×15 cm (wall 20 cm)", "വെട്ടുകല്ല് 30×20×15 cm (ഭിത്തി 20 cm)"], size: [300, 200, 150], thick: 0.2 },
    block: { label: ["Solid block 40×20×20 cm (wall 20 cm)", "സോളിഡ് ബ്ലോക്ക് 40×20×20 cm (ഭിത്തി 20 cm)"], size: [400, 200, 200], thick: 0.2 },
    brick: { label: ["Brick 19×9×9 cm (wall 23 cm)", "ഇഷ്ടിക 19×9×9 cm (ഭിത്തി 23 cm)"], size: [190, 90, 90], thick: 0.23 },
  };
  const k = pu === "ft" ? FT : 1;
  const plot = area(n(pl) * k * n(pw) * k);
  const con = concrete(n(cl) * n(cb) * n(ct), mix);
  const u = UNITS[unit];
  const mas = masonry(n(wl), n(wh), u.thick, u.size);
  const pls = plaster(n(pa), n(pt));
  const [mf, mi] = mToFtIn(n(m));
  const t = tiles(n(ta), [n(tw), n(th)], 5, n(box));
  const holds = tankLitres(n(tl), n(tb), n(tH)), need = dailyNeed(n(ppl));
  const field = (label: string, v: string, set: (s: string) => void, step = "any") => (
    <label className="field small">{label}<input className="input mono" type="number" min={0} step={step} inputMode="decimal" value={v} onChange={(e) => set(e.target.value)} /></label>
  );
  const out = (big: string, small: string) => <div className="tb-out"><strong>{big}</strong> <span className="small muted">{small}</span></div>;
  return (
    <div className="brand dash" style={{ minHeight: "100vh" }}>
      <header className="dash-top">
        <div className="dash-top-in">
          <button className="btn ghost" onClick={() => { window.location.hash = "#/"; }}>{w("back")}</button>
          <strong className="grow">{w("title")}</strong>
          <AccountMenu />
        </div>
      </header>
      <main className="tb-main">
        <section className="page-hero tb-hero"><h1>{w("title")}</h1><p>{w("lead")}</p></section>
        <div className="tb-grid">
          <section className="card col tb-card" data-testid="tb-units">
            <h2>{w("units")}</h2>
            <div className="row tb-row">{field(w("feet"), ft, setFt)}{field(w("inches"), inch, setInch)}</div>
            {out(`${f(ftInToM(n(ft), n(inch)), 3)} m`, `= ${f(ftInToM(n(ft), n(inch)) * 100, 1)} cm`)}
            <div className="row tb-row">{field(w("metres"), m, setM)}</div>
            {n(m) > 0 && out(`${mf}′ ${mi}″`, `${w("feet")} / ${w("inches")}`)}
          </section>
          <section className="card col tb-card" data-testid="tb-plot">
            <h2>{w("plot")}</h2>
            <div className="row tb-row">{field(w("length"), pl, setPl)}{field(w("width"), pw, setPw)}
              <label className="field small">{w("unit")}<select className="input" value={pu} onChange={(e) => setPu(e.target.value as "ft" | "m")}>
                <option value="ft">{w("feet")}</option><option value="m">{w("metres")}</option></select></label></div>
            {out(`${f(plot.cents)} cents`, `${f(plot.sqft, 0)} sq ft · ${f(plot.m2, 1)} m²`)}
          </section>
          <section className="card col tb-card" data-testid="tb-concrete">
            <h2>{w("concrete")}</h2>
            <div className="row tb-row">{field(`${w("length")} (m)`, cl, setCl)}{field(`${w("width")} (m)`, cb, setCb)}{field(`${w("thick")} (m)`, ct, setCt)}
              <label className="field small">{w("mix")}<select className="input" value={mix} onChange={(e) => setMix(e.target.value as Mix)}>
                {(Object.keys(MIXES) as Mix[]).map((x) => <option key={x} value={x}>{x.replace("_", ".")} ({MIXES[x].join(":")})</option>)}</select></label></div>
            {out(`${Math.ceil(con.bags)} ${w("bags")}`, `${w("sand")} ${f(con.sandM3)} m³ (${f(con.sandM3 * 35.3147, 0)} cft) · ${w("metal")} ${f(con.aggregateM3)} m³ (${f(con.aggregateM3 * 35.3147, 0)} cft)`)}
            <span className="tiny muted">{w("rule")}: {lang === "ml" ? "ഉണങ്ങിയ അളവ് = നനഞ്ഞ അളവ് × 1.54; ഒരു ചാക്ക് = 50 kg." : "dry volume = wet volume × 1.54; one bag = 50 kg."}</span>
          </section>
          <section className="card col tb-card" data-testid="tb-wall">
            <h2>{w("wall")}</h2>
            <div className="row tb-row">{field(`${w("length")} (m)`, wl, setWl)}{field(`${w("height")} (m)`, wh, setWh)}</div>
            <label className="field small">{w("kind")}<select className="input" value={unit} onChange={(e) => setUnit(e.target.value)}>
              {Object.entries(UNITS).map(([key, v]) => <option key={key} value={key}>{v.label[lang === "ml" ? 1 : 0]}</option>)}</select></label>
            {out(`${f(mas.units, 0)} ${w("units_n")}`, `${w("mortar")}: ${Math.ceil(mas.bags)} ${w("bags")}, ${w("sand")} ${f(mas.sandM3)} m³`)}
          </section>
          <section className="card col tb-card" data-testid="tb-plaster">
            <h2>{w("plaster")}</h2>
            <div className="row tb-row">{field(w("areaM2"), pa, setPa)}{field(w("mm"), pt, setPt)}</div>
            {out(`${Math.ceil(pls.bags)} ${w("bags")}`, `${w("sand")} ${f(pls.sandM3)} m³ · 1:4`)}
          </section>
          <section className="card col tb-card" data-testid="tb-paint">
            <h2>{w("paint")}</h2>
            <div className="row tb-row">{field(w("areaM2"), paA, setPaA)}{field(w("coats"), coats, setCoats, "1")}{field(w("cover"), cov, setCov)}</div>
            {out(`${f(paint(n(paA), n(coats), n(cov) || 10), 1)} ${w("litres")}`, "")}
          </section>
          <section className="card col tb-card" data-testid="tb-steel">
            <h2>{w("steel")}</h2>
            <div className="row tb-row">{field(w("dia"), dia, setDia, "1")}{field(w("lengthM"), sl, setSl)}</div>
            {out(`${f(steelKg(n(dia), n(sl)), 2)} kg`, `${f(n(dia) * n(dia) / 162, 3)} kg/m (d²/162)`)}
          </section>
          <section className="card col tb-card" data-testid="tb-tiles">
            <h2>{w("tiles")}</h2>
            <div className="row tb-row">{field(w("areaM2"), ta, setTa)}{field(`${w("tile")} L`, tw, setTw, "1")}{field(`${w("tile")} B`, th, setTh, "1")}{field(w("perBox"), box, setBox, "1")}</div>
            {out(`${t.tiles} ${w("tilesN")}`, t.boxes ? `${t.boxes} ${w("boxes")}` : "")}
          </section>
          <section className="card col tb-card" data-testid="tb-schedule">
            <h2>{w("plan")}</h2>
            <div className="row tb-row">{field(w("sqft"), sq, setSq, "1")}{field(w("floorsN"), nf, setNf, "1")}
              <label className="field small">{w("start")}<input className="input mono" type="date" value={start} onChange={(e) => setStart(e.target.value)} /></label></div>
            {(() => {
              const d0 = new Date(start + "T00:00:00"), s = schedule(n(sq), n(nf) || 1, isNaN(d0.getTime()) ? new Date() : d0);
              const day = (d: Date) => d.toLocaleDateString(lang === "ml" ? "ml-IN" : "en-IN", { day: "numeric", month: "short", year: "numeric" });
              const name = (k: StageKey) => w(k === "plaster" ? "plaster_s" : k === "paint" ? "paint_s" : k);
              return (
                <>
                  {out(`${s.weeks} ${w("weeksN")}`, `${w("about")} ${f(s.weeks / 4.35, 1)} ${w("months")} · ${w("finish")} ${day(s.end)}`)}
                  <table className="data small"><tbody>{s.rows.map((r, i) => (
                    <tr key={i}><td>{name(r.key)}{r.key === "walls" || r.key === "slab" ? ` (${r.floor + 1})` : ""}{r.monsoon && <span className="chip warn tiny"> {w("monsoon")}</span>}</td>
                      <td className="mono">{r.weeks}</td><td className="mono tiny">{day(r.from)}</td></tr>
                  ))}</tbody></table>
                  <span className="tiny muted">{w("planNote")}</span>
                </>
              );
            })()}
          </section>
          <section className="card col tb-card" data-testid="tb-water">
            <h2>{w("water")}</h2>
            <div className="row tb-row">{field(w("people"), ppl, setPpl, "1")}</div>
            <div className="row tb-row">{field("L", tl, setTl)}{field("B", tb, setTb)}{field("H", tH, setTH)}</div>
            <span className="tiny muted">{w("tankSize")}</span>
            {out(`${f(holds, 0)} L`, `${w("holds")} · ${w("need")}: ${f(need, 0)} L · ${need ? f(holds / need, 1) : "-"} ${w("days")}`)}
          </section>
        </div>
      </main>
    </div>
  );
}


/** Home page: the time, and a compass from the phone's own sensor (to see which way the plot and road face). */
export function CompassClock() {
  const [lang] = useLang();
  const [now, setNow] = useState(new Date());
  const [heading, setHeading] = useState<number | null>(null);
  const [asked, setAsked] = useState(false);
  const [silent, setSilent] = useState(false);  // asked, but no reading came: no sensor, or the browser blocks it
  useEffect(() => { if (!asked || heading != null) return; const id = window.setTimeout(() => setSilent(true), 2500); return () => window.clearTimeout(id); }, [asked, heading]);
  useEffect(() => { const id = window.setInterval(() => setNow(new Date()), 1000 * 15); return () => window.clearInterval(id); }, []);
  useEffect(() => {
    const on = (e: DeviceOrientationEvent & { webkitCompassHeading?: number }) => {
      const h = e.webkitCompassHeading ?? (e.absolute && e.alpha != null ? 360 - e.alpha : null);
      if (h != null) setHeading(Math.round(h) % 360);
    };
    window.addEventListener("deviceorientationabsolute", on as EventListener);
    window.addEventListener("deviceorientation", on as EventListener);
    return () => { window.removeEventListener("deviceorientationabsolute", on as EventListener); window.removeEventListener("deviceorientation", on as EventListener); };
  }, [asked]);
  const ask = async () => {  // iPhone asks for permission before it shares the compass
    const D = DeviceOrientationEvent as unknown as { requestPermission?: () => Promise<string> };
    if (D.requestPermission) await D.requestPermission().catch(() => undefined);
    setAsked(true);
  };
  const dirs = lang === "ml" ? ["വടക്ക്", "വടക്കുകിഴക്ക്", "കിഴക്ക്", "തെക്കുകിഴക്ക്", "തെക്ക്", "തെക്കുപടിഞ്ഞാറ്", "പടിഞ്ഞാറ്", "വടക്കുപടിഞ്ഞാറ്"]
    : ["North", "North-east", "East", "South-east", "South", "South-west", "West", "North-west"];
  const facing = heading == null ? null : dirs[Math.round(heading / 45) % 8];
  const locale = lang === "ml" ? "ml-IN" : "en-IN";
  return (
    <div className="card col cc-card" data-testid="compass-clock">
      <div className="row" style={{ gap: 14, alignItems: "center" }}>
        <svg className="cc-dial" viewBox="-50 -50 100 100" role="img" aria-label={facing ? `${facing} ${heading}°` : "Compass"}>
          <circle r="46" className="cc-ring" />
          <g style={{ transform: `rotate(${-(heading ?? 0)}deg)`, transition: "transform 0.3s" }}>
            {["N", "E", "S", "W"].map((d, i) => <text key={d} x={Math.sin(i * Math.PI / 2) * 34} y={-Math.cos(i * Math.PI / 2) * 34 + 4} className={d === "N" ? "cc-n" : "cc-d"}>{d}</text>)}
            <path d="M0,-26 L6,0 L0,6 L-6,0 Z" className="cc-north" /><path d="M0,26 L6,0 L0,-6 L-6,0 Z" className="cc-south" />
          </g>
        </svg>
        <div className="col" style={{ gap: 2 }}>
          <strong className="cc-time">{now.toLocaleTimeString(locale, { hour: "numeric", minute: "2-digit" })}</strong>
          <span className="small muted">{now.toLocaleDateString(locale, { weekday: "long", day: "numeric", month: "long" })}</span>
          <span className="small">{facing ? (lang === "ml" ? `നിങ്ങൾ നോക്കുന്നത്: ${facing} (${heading}°)` : `You are facing ${facing} (${heading}°)`)
            : silent && !window.isSecureContext ? (lang === "ml" ? "ഈ ലിങ്ക് https അല്ലാത്തതിനാൽ ബ്രൗസർ കോമ്പസ് തടയുന്നു. ഫോണിൽ https ലിങ്കിൽ തുറക്കുക." : "The browser blocks the compass on a plain http link. Open the app over https on the phone.")
            : silent ? (lang === "ml" ? "ഈ ഉപകരണത്തിൽ കോമ്പസ് സെൻസർ ഇല്ല (മിക്ക ലാപ്‌ടോപ്പുകളിലും ഇല്ല). ഫോണിൽ തുറക്കുക." : "This device has no compass sensor (most laptops do not). Open the app on a phone.")
            : lang === "ml" ? "ഫോണിൽ തുറന്നാൽ കോമ്പസ് പ്രവർത്തിക്കും." : "Open on a phone to use the compass."}</span>
          {heading == null && !asked && "DeviceOrientationEvent" in window && (
            <button className="btn sm ghost" style={{ alignSelf: "flex-start" }} onClick={() => void ask()}>{lang === "ml" ? "കോമ്പസ് ഓണാക്കുക" : "Turn on the compass"}</button>
          )}
        </div>
      </div>
    </div>
  );
}
