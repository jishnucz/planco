import { useEffect, useState } from "react";
import { api } from "../api";
import { fmt, useLang } from "../i18n";

/** Which drawing is approved for building, and whether the plan has changed since. */
export function ApprovedDrawing({ projectId, revision, busy }: { projectId: string; revision: number; busy: boolean }) {
  const [, , t] = useLang();
  const [approved, setApproved] = useState<Awaited<ReturnType<typeof api.versions>>[number] | null | undefined>(undefined);
  const load = () => api.versions(projectId).then((vs) => setApproved(vs.find((v) => v.kind === "approved") ?? null)).catch(() => setApproved(null));
  useEffect(() => { void load(); }, [projectId, revision]);  // eslint-disable-line react-hooks/exhaustive-deps
  if (approved === undefined) return null;
  return (
    <div className={"card flat col" + (approved && !approved.same_as_current ? " approved-stale" : "")} style={{ gap: 6 }} data-testid="approved-drawing">
      <strong>{t("apTitle")}</strong>
      {approved ? (
        <span className="small">{fmt(t("hVersion"), { n: approved.number })}, {new Date(approved.created_at).toLocaleDateString()}.{" "}
          {approved.same_as_current ? t("apSame") : <strong>{t("apChanged")}</strong>}</span>
      ) : <span className="small muted">{t("apNone")}</span>}
      {!(approved && approved.same_as_current) && (
        <button className="btn" disabled={busy} onClick={async () => {
          if (!window.confirm(t("apConfirm"))) return;
          await api.saveVersion(projectId, "Approved drawing", "approved");
          await load();
        }}>{t("apMark")}</button>
      )}
    </div>
  );
}
