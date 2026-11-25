import type { Alternative, ArtifactT, AssistantResult, CompareResult, Derived, DrawingReading, Model, Pack, ProjectPayload, PermitStatus, Quantities, SurveyResult } from "./types";

const TOKEN_KEY = "kbp.token";

export function getToken(): string | null {
  try { return localStorage.getItem(TOKEN_KEY); } catch { return null; }
}
export function setToken(token: string | null): void {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch { /* storage unavailable: session-only login */ }
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

/** Fired when the session ends: `detail` is the message for the sign-in screen ("" after the user signs out). */
export const SIGNED_OUT = "kbp:signed-out";
const endSession = (message: string) => { setToken(null); window.dispatchEvent(new CustomEvent(SIGNED_OUT, { detail: message })); };

let writes = 0;  // changes on their way to the server

/** Sign out here (and on the server). Asks first while a change is still being saved. */
export async function signOut(): Promise<void> {
  if (writes > 0 && !window.confirm("Changes are still saving. Sign out anyway?")) return;
  await api.logout().catch(() => undefined);
  window.location.hash = "#/login";  // signed out: the sign-in page, not the plan that was open
  endSession("");
}

const OFFLINE = "Cannot reach the PlanCo server. Start it with start.bat (or check its window for an error), then try again.";

/** The person's own AI keys: which services have one (last four characters only) and which is used. */
export interface AiKeys { providers: { id: string; name: string }[]; saved: Record<string, string>; use: string | null; can_save: boolean }

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") writes++;
  let res: Response;
  try {
    res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new ApiError(0, OFFLINE);
  } finally {
    if (method !== "GET") writes--;
  }
  // a session that ended (expired, or signed out on another device) goes back to sign-in, keeping the page address
  if (res.status === 401 && token && !path.startsWith("/api/auth/")) endSession("Your session ended. Sign in again to continue where you were.");
  if (!res.ok) {
    // never show a bare "Internal Server Error": say what happened and what to do
    let msg = res.status === 502 || res.status === 503 || res.status === 504 ? OFFLINE
      : res.status >= 500 ? `The server hit a problem (error ${res.status}). Nothing was changed: please try again.` : res.statusText;
    try {
      const j = await res.json();
      if (j.detail) msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch { /* keep the message above */ }
    throw new ApiError(res.status, msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  register: (email: string, password: string, name: string) =>
    request<{ token: string; user: { email: string; name: string } }>("POST", "/api/auth/register", { email, password, name }),
  forgot: (email: string) => request<{ ok: boolean; message: string }>("POST", "/api/auth/forgot", { email }),
  resetPassword: (token: string, password: string) => request<{ ok: boolean }>("POST", "/api/auth/reset", { token, password }),
  share: (id: string) => request<{ token: string }>("POST", `/api/projects/${id}/share`),
  unshare: (id: string) => request<{ ok: boolean }>("DELETE", `/api/projects/${id}/share`),
  commentShared: (token: string, name: string, text: string) => request<{ ok: boolean }>("POST", `/api/shared/${encodeURIComponent(token)}/comments`, { name, text }),
  comments: (id: string) => request<{ id: number; author: string; text: string; revision: number; created_at: string }[]>("GET", `/api/projects/${id}/comments`),
  deleteComment: (id: string, commentId: number) => request<{ ok: boolean }>("DELETE", `/api/projects/${id}/comments/${commentId}`),
  shared: (token: string) => request<{ name: string; revision: number; updated_at: string; model: Model; derived: Derived }>("GET", `/api/shared/${encodeURIComponent(token)}`),
  deleteAccount: (password: string) => request<{ ok: boolean }>("POST", "/api/account/delete", { password }),
  myAi: () => request<AiKeys>("GET", "/api/account/ai"),
  saveAiKey: (provider: string, api_key: string) => request<AiKeys>("PUT", "/api/account/ai", { provider, api_key }),
  removeAiKey: (provider: string) => request<AiKeys>("DELETE", `/api/account/ai/${encodeURIComponent(provider)}`),
  login: (email: string, password: string) =>
    request<{ token: string; user: { email: string; name: string } }>("POST", "/api/auth/login", { email, password }),
  logout: () => request<{ ok: boolean }>("POST", "/api/auth/logout"),
  logoutAll: () => request<{ ok: boolean }>("POST", "/api/auth/logout-all"),
  sendFeedback: (text: string, page: string) => request<{ ok: boolean }>("POST", "/api/feedback", { text, page }),
  contact: (name: string, email: string, message: string, website: string) => request<{ ok: boolean }>("POST", "/api/contact", { name, email, message, website }),
  me: () => request<Me>("GET", "/api/auth/me"),
  health: () => request<{ ok: boolean; ai_provider: string; dwg_export: boolean; vision: boolean; demo_login: boolean; ai_pictures?: boolean }>("GET", "/api/health"),
  aiPicture: (id: string, image: string, style: "day" | "evening" | "monsoon") =>
    request<{ image: string; model: string; note: string }>("POST", `/api/projects/${id}/ai-picture`, { image_base64: image, style }),
  keepSource: (id: string, filename: string, content_base64: string) =>
    request<{ source_id: string }>("POST", `/api/projects/${id}/source`, { filename, content_base64 }),
  reviewReading: (reading: DrawingReading, traced = false) => request<DrawingReading>("POST", `/api/review-reading?traced=${traced}`, reading),
  readDrawing: (id: string, filename: string, content_base64: string) =>
    request<{ reading: DrawingReading; source_id: string }>("POST", `/api/projects/${id}/read-drawing`, { filename, content_base64 }),
  applyReading: (id: string, reading: DrawingReading, build_rooms: boolean, base_revision: number, place_openings = true, source_id: string | null = null) =>
    request<ProjectPayload & { notes: string[] }>("POST", `/api/projects/${id}/apply-reading`, { reading, build_rooms, base_revision, place_openings, source_id }),
  issues: (id: string) => request<SiteIssueT[]>("GET", `/api/projects/${id}/issues`),
  createIssue: (id: string, body: { title: string; location: string; details: string; assigned_to: string; photos: { filename: string; content_base64: string }[] }) =>
    request<SiteIssueT>("POST", `/api/projects/${id}/issues`, body),
  updateIssue: (id: string, iid: string, body: { status?: string; note?: string; add_photos?: { filename: string; content_base64: string }[] }) =>
    request<SiteIssueT>("PATCH", `/api/projects/${id}/issues/${iid}`, body),
  jurisdictions: () => request<Pack[]>("GET", "/api/jurisdictions"),
  survey: (m: { ab: number; bc: number; cd: number; da: number; ac: number; bd?: number | null }) =>
    request<SurveyResult>("POST", "/api/survey/quadrilateral", { ...m, bd: m.bd || null }),
  projects: () => request<{ id: string; name: string; revision: number; updated_at: string; is_sample: boolean }[]>("GET", "/api/projects"),
  createProject: (name: string, demo = false, jurisdiction = "IN-KL", design?: string) =>
    request<ProjectPayload>("POST", "/api/projects", { name, demo, jurisdiction, design }),
  designs: (limit?: number) => request<Design[]>("GET", `/api/designs${limit ? `?limit=${limit}` : ""}`),
  localBodies: (code: string) => request<{ districts: Record<string, { grama_panchayat: string[]; municipality: string[]; corporation: string[] }>; note: string }>(
    "GET", `/api/jurisdictions/${code}/local-bodies`),
  surveyPolygon: (sides: number[], diagonals: number[], inward: number[], checks: Record<string, number>) =>
    request<import("./components/PlotShape").ShapeResult>("POST", "/api/survey/polygon", { sides, diagonals, inward, checks }),
  rectangleCheck: (width: number, length: number, diagonal: number) =>
    request<{ rectangle: boolean; message: string }>("POST", "/api/survey/rectangle-check", { width, length, diagonal }),
  profile: () => request<Profile>("GET", "/api/profile"),
  saveProfile: (p: Omit<Profile, "email">) => request<Profile>("PUT", "/api/profile", p),
  changePassword: (current: string, next: string) => request<{ ok: boolean }>("POST", "/api/auth/password", { current, new: next }),
  aiSettings: () => request<AISettings>("GET", "/api/settings/ai"),
  saveAiSettings: (provider: string, api_key: string, base_url = "", model = "", fallback?: boolean) =>
    request<AISettings>("PUT", "/api/settings/ai", { provider, api_key, base_url, model, fallback }),
  services: (id: string, kinds: ServiceKind[], base_revision: number) =>
    request<ProjectPayload & { notes: string[] }>("POST", `/api/projects/${id}/services`, { kinds, base_revision }),
  deleteProject: (id: string) => request<{ ok: boolean }>("DELETE", `/api/projects/${id}`),
  project: (id: string) => request<ProjectPayload>("GET", `/api/projects/${id}`),
  saveModel: (id: string, model: Model, base_revision: number, action = "model.update") =>
    request<ProjectPayload>("PUT", `/api/projects/${id}/model`, { model, base_revision, action }),
  ops: (id: string, ops: Record<string, unknown>[], base_revision: number, strict = false, source = "editor") =>
    request<ProjectPayload>("POST", `/api/projects/${id}/ops`, { ops, base_revision, strict, source }),
  generate: (id: string, count: number, seed: number, model?: Model) =>
    request<{ alternatives: Alternative[]; conflicts: string[]; questions: string[]; note?: string }>("POST", `/api/projects/${id}/generate`, { count, seed, model }),
  assistant: (id: string, message: string) => request<AssistantResult>("POST", `/api/projects/${id}/assistant`, { message }),
  chat: (id: string) => request<{ role: string; text: string; questions?: string[]; created_at: string }[]>("GET", `/api/projects/${id}/chat`),
  versions: (id: string) => request<{ id: string; number: number; label: string; kind: string; created_at: string; same_as_current: boolean }[]>("GET", `/api/projects/${id}/versions`),
  saveVersion: (id: string, label: string, kind: "manual" | "approved" = "manual") => request<{ id: string; number: number }>("POST", `/api/projects/${id}/versions`, { label, kind }),
  restoreVersion: (id: string, vid: string) => request<ProjectPayload>("POST", `/api/projects/${id}/versions/${vid}/restore`),
  compare: (id: string, a: string, b = "working") => request<CompareResult>("GET", `/api/projects/${id}/compare?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`),
  undo: (id: string, base_revision: number) => request<ProjectPayload>("POST", `/api/projects/${id}/undo`, { base_revision }),
  redo: (id: string, base_revision: number) => request<ProjectPayload>("POST", `/api/projects/${id}/redo`, { base_revision }),
  restorePrevious: (id: string, base_revision: number) => request<ProjectPayload>("POST", `/api/projects/${id}/restore-previous`, { base_revision }),
  duplicate: (id: string, name: string) => request<ProjectPayload>("POST", `/api/projects/${id}/duplicate`, { name }),
  quantities: (id: string) => request<Quantities>("GET", `/api/projects/${id}/quantities`),
  permit: (id: string) => request<PermitStatus>("GET", `/api/projects/${id}/permit`),
  concept: (id: string, style: string, materials: string, view: "exterior" | "interior") =>
    request<{ prompt: string; available: boolean; reason: string; label: string }>("POST", `/api/projects/${id}/concept`, { style, materials, view }),
  importReference: (id: string, filename: string, content_base64: string, units_to_mm?: number) =>
    request<ProjectPayload & { import: Record<string, unknown> }>("POST", `/api/projects/${id}/references`, { filename, content_base64, units_to_mm }),
  underlay: (id: string, ref: string) =>
    request<{ lines: number[][]; texts: { x: number; y: number; h: number; text: string; rot: number }[]; truncated: boolean; offset: { x: number; y: number } }>(
      "GET", `/api/projects/${id}/references/${ref}/underlay`),
  referenceRooms: (id: string, ref: string, base_revision: number, apply: boolean) =>
    request<Partial<ProjectPayload> & { applied: boolean; rooms?: string[]; report: { rooms: { name: string; clear_mm: number[]; size_text: string | null }[]; notes: string[]; units_to_mm: number } }>(
      "POST", `/api/projects/${id}/references/${ref}/rooms`, { base_revision, apply }),
  updateReference: (id: string, ref: string, base_revision: number, patch: { visible?: boolean; remove?: boolean }) =>
    request<ProjectPayload>("PUT", `/api/projects/${id}/references/${ref}`, { base_revision, ...patch }),
  editReferenceCopy: (id: string, ref: string, edits: Record<string, unknown>[]) =>
    request<ArtifactT>("POST", `/api/projects/${id}/references/${ref}/edit`, { edits }),
  exportFile: (id: string, kind: "dxf" | "dwg" | "pdf" | "csv" | "package" | "ifc" | "estimate" | "svg" | "forms" | "predcr", units?: "m" | "mm", cad_version: CadVersion = getCadVersion(),
    paper: Paper = getPaper(), completion = false) =>
    request<ArtifactT>("POST", `/api/projects/${id}/exports`, { kind, units, cad_version, paper, completion }),
  aiStatus: () => request<{ provider: string; model: string | null; vision_model: string | null; configured: boolean; uses: string[]; not_ai: string[] }>("GET", "/api/ai/status"),
  aiTest: () => request<{ ok: boolean; provider: string; message?: string; latency_ms?: number }>("POST", "/api/ai/test"),
  review: (id: string, item_id: string, status: string, note: string, base_revision: number) =>
    request<ProjectPayload>("PUT", `/api/projects/${id}/review`, { item_id, status, note, base_revision }),
  audit: (id: string) => request<{ action: string; detail: Record<string, unknown>; created_at: string }[]>("GET", `/api/projects/${id}/audit`),
};

export type ServiceKind = "well" | "septic_tank" | "soak_pit" | "waste_pit" | "rainwater_pit" | "swimming_pool" | "trees";
export interface Profile { email: string; name: string; phone: string; role: string; licence_no: string; office_address: string; company: string; demo?: boolean }
export interface Me { id: string; email: string; name: string; demo: boolean }
export interface AISettings { editable: boolean; provider: string; model: string | null; keys: Record<string, boolean>; note: string; fallback: boolean }
export interface Design {
  id: string; title: string; plot_ft: [number, number]; cents: number; road_side: string; bedrooms: number; floors: number;
  roof: string; car_porch: boolean; builtup_sqft: number; derived: import("./types").Derived;
}

// Paper size for the permit drawing. A3 is the usual size; A4 puts one drawing per page at a readable scale.
export type Paper = "A4" | "A3" | "A2" | "A1";
export const PAPERS: [Paper, string][] = [
  ["A3", "A3 (usual for Panchayat / K-SMART)"], ["A4", "A4 (one drawing per page)"], ["A2", "A2"], ["A1", "A1"],
];
export function getPaper(): Paper {
  try { return (localStorage.getItem("kbp.paper") as Paper) || "A3"; } catch { return "A3"; }
}
export function setPaper(v: Paper): void {
  try { localStorage.setItem("kbp.paper", v); } catch { /* no storage */ }
}

// DXF release for CAD downloads. R2000 opens in AutoCAD 2000 and every later release, including 2007.
export type CadVersion = "R2000" | "R2004" | "R2007" | "R2010" | "R2013" | "R2018";
export const CAD_VERSIONS: [CadVersion, string][] = [
  ["R2000", "AutoCAD 2000 format (opens in 2000, 2007 and all newer)"], ["R2004", "AutoCAD 2004 format"],
  ["R2007", "AutoCAD 2007 format"], ["R2010", "AutoCAD 2010 format"], ["R2013", "AutoCAD 2013 format"], ["R2018", "AutoCAD 2018 format"],
];
export function getCadVersion(): CadVersion {
  try { return (localStorage.getItem("kbp.cad") as CadVersion) || "R2000"; } catch { return "R2000"; }
}
export function setCadVersion(v: CadVersion): void {
  try { localStorage.setItem("kbp.cad", v); } catch { /* no storage */ }
}

export async function fileToBase64(file: File): Promise<string> {
  const buf = new Uint8Array(await file.arrayBuffer());
  let bin = "";
  for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode(...buf.subarray(i, i + 0x8000));
  return btoa(bin);
}

export async function downloadArtifact(a: ArtifactT): Promise<void> {
  const token = getToken();
  const res = await fetch(`/api/artifacts/${a.id}/download`, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!res.ok) throw new ApiError(res.status, "Download failed");
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = a.filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export interface SiteIssueT {
  id: string; number: number; title: string; location: string; details: string; assigned_to: string;
  status: "open" | "in_progress" | "awaiting_inspection" | "resolved"; photos: { n: number; filename: string }[];
  history: { at: string; by: string; status: string; note: string }[]; created_at: string; updated_at: string;
}

/** A file the API serves behind sign-in, as a local URL for <img> or a download. */
export async function authedBlobUrl(path: string): Promise<string> {
  const token = getToken();
  const res = await fetch(path, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!res.ok) throw new ApiError(res.status, "Could not load the file");
  return URL.createObjectURL(await res.blob());
}

/** "Download my data": everything stored for the signed-in account, as one JSON file. */
export async function downloadMyData(): Promise<void> {
  const url = await authedBlobUrl("/api/account/export");
  const link = document.createElement("a");
  link.href = url;
  link.download = "planco-my-data.json";
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
