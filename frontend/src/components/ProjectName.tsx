import { useState } from "react";

/** The project name in the header: click to rename, Enter to save, Escape to cancel. */
export function ProjectName({ name, busy, onRename }: { name: string; busy: boolean; onRename: (name: string) => void }) {
  const [edit, setEdit] = useState<string | null>(null);
  const done = () => {
    const v = edit?.trim();
    setEdit(null);
    if (v && v !== name) onRename(v.slice(0, 300));
  };
  if (edit !== null) {
    return <input className="input project-name-input" autoFocus value={edit} aria-label="Project name" maxLength={300}
      onChange={(e) => setEdit(e.target.value)} onBlur={done}
      onKeyDown={(e) => { if (e.key === "Enter") done(); if (e.key === "Escape") setEdit(null); }} />;
  }
  return (
    <button type="button" className="project-name" disabled={busy} title="Rename this plan" onClick={() => setEdit(name)}>
      <span className="project-name-text">{name}</span><span aria-hidden className="project-name-pen">✎</span>
    </button>
  );
}
