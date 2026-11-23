import { useState } from "react";
import { useLang } from "../i18n";
import type { Model } from "../types";

/** Plot location on Google Maps (embedded satellite view). For orientation only - not a survey. */
export function MapCard({ model, busy, onSave, labels }: {
  model: Model; busy: boolean; onSave: (m: Model) => Promise<unknown>;
  labels?: { title: string; useMyLocation: string };
}) {
  const [, , t] = useLang();
  const loc = model.plot.location;
  const [address, setAddress] = useState(loc.address);
  const [err, setErr] = useState("");
  const has = loc.lat != null && loc.lng != null;
  const query = has ? `${loc.lat},${loc.lng}` : loc.address;
  const save = (patch: Partial<Model["plot"]["location"]>) => {
    const m = structuredClone(model);
    m.plot.location = { ...m.plot.location, ...patch };
    return onSave(m);
  };
  const locate = () => {
    if (!navigator.geolocation) { setErr("This browser cannot share its location."); return; }
    navigator.geolocation.getCurrentPosition(
      (pos) => { setErr(""); void save({ lat: +pos.coords.latitude.toFixed(6), lng: +pos.coords.longitude.toFixed(6) }); },
      (e) => setErr(`Location not available: ${e.message}`), { enableHighAccuracy: true, timeout: 15000 });
  };
  return (
    <div className="card flat col">
      <div className="section-title">{labels?.title ?? "Location on map"}</div>
      <div className="row">
        <input className="input" placeholder="Village, landmark or address" value={address} onChange={(e) => setAddress(e.target.value)} />
        <button className="btn sm" disabled={busy || !address.trim()} onClick={() => void save({ address: address.trim(), lat: null, lng: null })}>{t("mapShow")}</button>
      </div>
      <button className="btn sm" disabled={busy} onClick={locate}>{labels?.useMyLocation ?? "Use my current location"}</button>
      {err && <div className="notice small">{err}</div>}
      {query ? (
        <>
          <iframe title="Plot location map" style={{ width: "100%", height: 220, border: 0, borderRadius: 8 }} loading="lazy"
            referrerPolicy="no-referrer-when-downgrade" src={`https://maps.google.com/maps?q=${encodeURIComponent(query)}&t=k&z=19&output=embed`} />
          <div className="row tiny">
            <a href={`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(query)}`} target="_blank" rel="noreferrer">Open in Google Maps</a>
            {has && <span className="muted mono">{loc.lat}, {loc.lng}</span>}
          </div>
          <p className="tiny muted" style={{ margin: 0 }}>Map imagery is for orientation (roads, paths, neighbours). It is not a survey and does not show legal boundaries.</p>
        </>
      ) : <span className="tiny muted">{t("mapNone")}</span>}
    </div>
  );
}
