import { useEffect, useState } from "react";
import { api, getToken } from "../api";
import { fmt, useLang } from "../i18n";
import type { ProjectPayload } from "../types";

type Art = ProjectPayload["artifacts"][number];

/** The drawing the user uploaded, unchanged, to compare with the plan built from it; and the way back to the plan
 *  exactly as it was first read. */
export function SourceView({ projectId, source, busy, onRestored }: {
  projectId: string; source: Art; busy: boolean; onRestored: (p: ProjectPayload) => void;
}) {
  const [, , t] = useLang();
  const [url, setUrl] = useState<string | null>(null);
  const [original, setOriginal] = useState<{ id: string; label: string } | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    let u = "";
    const token = getToken();
    fetch(`/api/artifacts/${source.id}/download`, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
      .then((r) => (r.ok ? r.blob() : Promise.reject(new Error(t("srcFailed")))))
      .then((b) => { u = URL.createObjectURL(b); setUrl(u); })
      .catch((e) => setErr((e as Error).message));
    api.versions(projectId).then((vs) => setOriginal(vs.find((v) => v.kind === "original") ?? null)).catch(() => undefined);
    return () => { if (u) URL.revokeObjectURL(u); };
  }, [projectId, source.id]);
  const pdf = (source.meta as { media?: string }).media === "application/pdf";
  return (
    <div className="source-view col">
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <strong className="grow">{fmt(t("srcTitle"), { x: source.filename })}</strong>
        {original && (
          <button className="btn" disabled={busy} onClick={async () => {
            if (!window.confirm(t("srcRestoreConfirm"))) return;
            onRestored(await api.restoreVersion(projectId, original.id));
          }}>{t("srcRestore")}</button>
        )}
      </div>
      <p className="tiny muted" style={{ margin: 0 }}>{t("srcHelp")}</p>
      {err && <div className="notice err small">{err}</div>}
      {url && (pdf ? <object data={url} type="application/pdf" className="source-img" aria-label="Your drawing" />
        : <img src={url} alt="Your uploaded drawing" className="source-img" />)}
    </div>
  );
}
