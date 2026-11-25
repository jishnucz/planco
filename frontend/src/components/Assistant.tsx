import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { useLang } from "../i18n";
import type { Alternative, AssistantResult, Model } from "../types";
import { PlanThumbnail } from "./PlanDrawing";

const SUGGESTIONS = [
  "Create a two-bedroom house within these plot boundaries",
  "Give me three alternative layouts",
  "Make the master bedroom 12 by 12 feet",
  "Move the kitchen next to the dining",
  "Increase the living room by 2 ft without changing the bedrooms",
  "Keep the staircase near the entrance",
];

type Entry =
  | { role: "user"; text: string }
  | { role: "assistant"; text: string; result?: AssistantResult; state?: "pending" | "applied" | "dismissed" };

const OP_LABEL: Record<string, string> = {
  set_room_size: "Set room size", move_edge: "Move wall", place_adjacent: "Place next to", swap_rooms: "Swap rooms",
  rename_room: "Rename", set_room_type: "Change type", lock_room: "Lock size", unlock_room: "Unlock size",
  add_opening: "Add opening", delete_room: "Delete room", set_room_length_width: "Set room size", move_main_entrance: "Move main entrance",
  add_room_beside: "Add room beside", add_road: "Add road", update_road: "Change road", delete_road: "Delete road", set_plot_size: "Change plot size",
  set_boundary_distance: "Set boundary distance", move_building: "Move building",
};

function describe(flat: Record<string, unknown>): string {
  const parts = [flat.room, flat.target_room ? `→ ${flat.target_room}` : null, flat.side ? `side ${flat.side}` : null,
    flat.width_mm ? `X ${Math.round(flat.width_mm as number)} mm` : null, flat.depth_mm ? `Y ${Math.round(flat.depth_mm as number)} mm` : null,
    flat.delta_mm ? `${(flat.delta_mm as number) > 0 ? "+" : ""}${Math.round(flat.delta_mm as number)} mm` : null,
    (flat.keep_unchanged as string[] | undefined)?.length ? `keep ${(flat.keep_unchanged as string[]).join(", ")}` : null,
    flat.name ? `"${flat.name}"` : null, flat.kind];
  return parts.filter(Boolean).join(" · ");
}

export function AssistantPanel({ projectId, busy, onApplyOps, onUseAlternative, onRequirements, onHistory, suggestions, intro }: {
  suggestions?: string[]; intro?: string;
  projectId: string; busy: boolean; onHistory: (action: "undo" | "redo" | "restore_previous_version") => Promise<boolean>;
  onApplyOps: (ops: Record<string, unknown>[], label: string) => Promise<boolean>;
  onUseAlternative: (alt: Alternative) => Promise<void>;
  onRequirements: (updates: Record<string, unknown> | null, plot: Model["plot"] | null) => Promise<void>;
}) {
  const [, , tr] = useLang();
  const [entries, setEntries] = useState<Entry[]>([]);
  const [text, setText] = useState("");
  const [thinking, setThinking] = useState(false);
  const [provider, setProvider] = useState("");
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api.chat(projectId).then((rows) => setEntries(rows.map((r) => (r.role === "user" ? { role: "user", text: r.text } : { role: "assistant", text: r.text })))).catch(() => undefined);
    api.health().then((h) => setProvider(h.ai_provider)).catch(() => undefined);
  }, [projectId]);
  // the latest message in view: scroll the chat's own box only (scrollIntoView also scrolled the page away from the plan on phones)
  useEffect(() => { const box = end.current?.closest(".tab-body"); if (box) box.scrollTop = box.scrollHeight; }, [entries, thinking]);

  const send = async (msg: string) => {
    const m = msg.trim();
    if (!m || thinking) return;
    setText("");
    setEntries((e) => [...e, { role: "user", text: m }]);
    setThinking(true);
    try {
      const result = await api.assistant(projectId, m);
      setEntries((e) => [...e, { role: "assistant", text: result.reply, result, state: "pending" }]);
    } catch (err) {
      setEntries((e) => [...e, { role: "assistant", text: `Request failed: ${(err as Error).message}` }]);
    } finally {
      setThinking(false);
    }
  };

  const setState = (idx: number, state: "applied" | "dismissed") =>
    setEntries((e) => e.map((x, i) => (i === idx && x.role === "assistant" ? { ...x, state } : x)));

  return (
    <div className="col" style={{ height: "100%", gap: 0 }}>
      <div className="tab-body" tabIndex={0} role="region" aria-label="Messages">  {/* scrolls: reachable with the keyboard */}
        <div className="chat">
          {entries.length === 0 && intro && <div className="card flat small">{intro}</div>}
          {entries.length === 0 && provider === "offline" && <div className="notice small" data-testid="ai-offline">{tr("aiOfflineNote")} <a href="#/profile/ai">{tr("aiAddKey")}</a></div>}
          {entries.length === 0 && !intro && (
            <div className="card flat col">
              <h3>Design assistant</h3>
              <p className="small muted">Describe changes in plain language. The assistant turns them into drafting operations;
                the geometry engine checks every operation before you approve it. Nothing is applied without your approval.</p>
              {provider && provider !== "offline" && <span className="chip info" style={{ alignSelf: "flex-start" }}>{`LLM: ${provider}`}</span>}
            </div>
          )}
          {entries.map((e, idx) => e.role === "user" ? (
            <div key={idx} className="msg user">{e.text}</div>
          ) : (
            <div key={idx} className="msg assistant col">
              <div className="bubble" style={e.result?.error ? { boxShadow: "0 0 0 1px var(--red)" } : undefined}>{e.text}
                {e.result?.error && <div className="tiny" style={{ color: "var(--red)", marginTop: 4 }}>Nothing was changed. The drawing is as it was.</div>}</div>
              {e.result && <ResultView r={e.result} state={e.state ?? "pending"} busy={busy}
                onQuestion={(q) => setText(q)}
                onApprove={async () => {
                  const r = e.result!;
                  if (r.history_action) {
                    if (await onHistory(r.history_action)) setState(idx, "applied");
                    return;
                  }
                  const ops = r.operations.filter((o) => o.ok && o.operation).map((o) => o.operation!) as Record<string, unknown>[];
                  if ((r.requirement_updates || r.proposed_plot) && !r.alternatives.length) await onRequirements(r.requirement_updates, r.proposed_plot);
                  if (ops.length && !(await onApplyOps(ops, "Assistant edit"))) return;
                  setState(idx, "applied");
                }}
                onDismiss={() => setState(idx, "dismissed")}
                onUse={async (alt) => { await onUseAlternative(alt); setState(idx, "applied"); }} />}
            </div>
          ))}
          {thinking && <div className="thinking" aria-live="polite"><i /><i /><i /> Working on it</div>}
          <div ref={end} />
        </div>
      </div>
      <div className="prompt-bar">
        <div className="suggest" style={{ marginBottom: 8 }}>
          {(suggestions ?? SUGGESTIONS).slice(0, entries.length ? 3 : 6).map((s) => <button key={s} onClick={() => setText(s)}>{s}</button>)}
        </div>
        <div className="prompt-box">
          <textarea aria-label="Message the design assistant" rows={2} value={text} placeholder="e.g. Make the kitchen 10 by 10 ft"
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(text); } }} />
          <div className="row"><span className="tiny muted">{tr("chatHint")}</span>
            {provider === "offline" && <a className="tiny" href="#/profile/ai">{tr("aiAddKey")}</a>}<span className="spacer" />
            <VoiceButton onText={(s) => setText((t) => (t ? t + " " : "") + s)} />
            <button className="btn primary sm" disabled={!text.trim() || thinking} onClick={() => void send(text)}>{tr("chatSend")}</button></div>
        </div>
      </div>
    </div>
  );
}

// the browser's own speech recognition (Chrome / Edge; it sends the audio to the browser maker's speech service)
type Rec = { lang: string; interimResults: boolean; start(): void; stop(): void; onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null; onend: (() => void) | null; onerror: (() => void) | null };
const SpeechRec = (window as unknown as { SpeechRecognition?: new () => Rec; webkitSpeechRecognition?: new () => Rec }).SpeechRecognition
  ?? (window as unknown as { webkitSpeechRecognition?: new () => Rec }).webkitSpeechRecognition;

export function VoiceButton({ onText }: { onText: (s: string) => void }) {
  const [on, setOn] = useState(false);
  const rec = useRef<Rec | null>(null);
  if (!SpeechRec) return null;
  const ml = (() => { try { return localStorage.getItem("kbp.lang") === "ml"; } catch { return false; } })();
  const toggle = () => {
    if (on) { rec.current?.stop(); return; }
    const r = new SpeechRec();
    r.lang = ml ? "ml-IN" : "en-IN";
    r.interimResults = false;
    r.onresult = (e) => onText(Array.from(e.results).map((x) => x[0].transcript).join(" "));
    r.onend = r.onerror = () => setOn(false);
    rec.current = r;
    r.start();
    setOn(true);
  };
  return (
    <button className="btn sm" aria-pressed={on} onClick={toggle} data-testid="voice"
      title={ml ? "സംസാരിക്കുക (ബ്രൗസറിന്റെ സ്പീച്ച് സേവനം ഉപയോഗിക്കുന്നു)" : "Speak instead of typing (uses the browser's speech service)"}>
      {on ? "■ " : "🎤 "}{ml ? (on ? "നിർത്തുക" : "സംസാരിക്കുക") : (on ? "Stop" : "Speak")}
    </button>
  );
}

function ResultView({ r, state, busy, onApprove, onDismiss, onUse, onQuestion }: {
  r: AssistantResult; state: "pending" | "applied" | "dismissed"; busy: boolean;
  onApprove: () => void; onDismiss: () => void; onUse: (a: Alternative) => void; onQuestion: (q: string) => void;
}) {
  const valid = r.operations.filter((o) => o.ok);
  const reqKeys = r.requirement_updates ? Object.keys(r.requirement_updates) : [];
  const siteKeys = r.site_updates ? Object.keys(r.site_updates) : [];
  const actionable = !!r.history_action || valid.length > 0 || ((reqKeys.length > 0 || siteKeys.length > 0) && r.alternatives.length === 0);
  return (
    <div className="col">
      {r.conflicts.map((c, i) => <div key={i} className="notice">{c}</div>)}
      {r.questions.length > 0 && (
        <div className="card flat col">
          <div className="section-title">Questions · click one to reply</div>
          {r.questions.map((q, i) => (
            <button key={i} className="list-item small" style={{ border: 0, background: "transparent", textAlign: "left" }}
              onClick={() => onQuestion(`Regarding "${q.slice(0, 60)}${q.length > 60 ? "…" : ""}": `)}>{q}</button>
          ))}
        </div>
      )}
      {reqKeys.length > 0 && (
        <div className="tool-chip"><span className="chip info">requirements</span>
          <span className="small">{reqKeys.map((k) => k === "room_requests"
            ? `extra rooms: ${(r.requirement_updates![k] as { type: string }[]).map((x) => (x.type === "prayer" ? "pooja room" : x.type.replace(/_/g, " "))).join(", ")}`
            : `${k.replace(/_/g, " ")}: ${JSON.stringify(r.requirement_updates![k])}`).join(" · ")}</span></div>
      )}
      {siteKeys.length > 0 && (
        <div className="tool-chip"><span className="chip info">site</span>
          <span className="small">{siteKeys.map((k) => `${k.replace(/_/g, " ")}: ${String(r.site_updates![k])}`).join(" · ")}</span></div>
      )}
      {r.operations.map((o, i) => (
        <div key={i} className="tool-chip">
          <span className={"chip " + (o.ok ? (o.conflicts?.length ? "warn" : "ok") : "err")}><span className="dot" />{o.ok ? (o.conflicts?.length ? "conflicts" : "valid") : "rejected"}</span>
          <div className="col" style={{ gap: 2 }}>
            <span className="name">{OP_LABEL[(o.flat.op as string)] ?? (o.flat.op as string)} · {describe(o.flat)}</span>
            {o.message && <span className="tiny muted">{o.message}</span>}
          </div>
        </div>
      ))}
      {actionable && state === "pending" && (
        <div className="approval">
          <div className="q">{r.history_action ? ({ undo: "Undo the last change?", redo: "Redo the last undone change?", restore_previous_version: "Restore the previous saved version? (You can undo this.)" })[r.history_action] : valid.length ? `Apply ${valid.length} validated operation${valid.length > 1 ? "s" : ""} to the drawing?` : siteKeys.length ? "Record these site details in the project?" : "Update the project requirements?"}</div>
          {r.operations.length > valid.length && <div className="tiny muted">Rejected operations will not be applied.</div>}
          <div className="row"><button className="btn primary sm" disabled={busy} onClick={onApprove}>Approve</button>
            <button className="btn sm" onClick={onDismiss}>Dismiss</button></div>
        </div>
      )}
      {state !== "pending" && actionable && <span className={"chip " + (state === "applied" ? "ok" : "")}>{state === "applied" ? "Applied — use Undo to revert" : "Dismissed"}</span>}
      {r.alternatives.length > 0 && (
        <div className="alt-grid">
          {r.alternatives.map((a) => (
            <div key={a.label} className="alt-card">
              <PlanThumbnail floor={a.derived.floors[0]} plot={a.derived.plot.boundary} width={320} height={150} />
              <div className="row"><strong>{a.label}</strong><span className="spacer" />
                <span className="mono tiny">{(a.derived.totals.builtup / 1e6).toFixed(1)} m²</span>
                <span className={"chip " + (a.errors ? "err" : a.warnings ? "warn" : "ok")}>{a.errors ? `${a.errors} errors` : `${a.warnings} warnings`}</span></div>
              {a.conflicts.map((c, i) => <div key={i} className="tiny muted">{c}</div>)}
              <button className="btn sm" disabled={busy || state === "applied"} onClick={() => onUse(a)}>Use {a.label}</button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
