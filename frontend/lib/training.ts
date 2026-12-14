// Training & Learning — shared types and pure helpers. The backend
// (apps/training) validates and enforces everything; these give instant
// feedback and consistent labels.
import { API_BASE } from "./config";

export type TrainingStatus = "assigned" | "in_progress" | "completed" | "failed" | "overdue";
export type MaterialType = "video" | "document" | "external_video";
export type Provider = "" | "youtube" | "vimeo" | "direct";

export interface PersonRef { id: string; name: string; employee_id: string; branch: string; department: string }

export interface MaterialProgress {
  opened_at: string | null;
  watched_seconds: number;
  last_position_seconds: number;
  duration_seconds: number | null;
  completed_at: string | null;
  completion_method: "" | "tracked" | "read" | "confirmed";
}

export interface Material {
  id: string;
  title: string;
  description: string;
  material_type: MaterialType;
  order: number;
  is_required: boolean;
  file_format: string;
  file_size: number;
  original_name: string;
  provider: Provider;
  embed_id: string;
  external_url: string;
  duration_seconds: number | null;
  min_view_seconds: number;
  allow_manual_completion: boolean;
  is_tracked: boolean;
  is_archived: boolean;
  /** Uploaded videos: "minio" (signed links that expire) or "cloudinary"; "" for other materials. */
  video_storage?: "minio" | "cloudinary" | "";
  /** Length read from the file by the server (seconds), when known. */
  detected_duration_seconds?: number | null;
  /** The detected length differs from the length progress is measured against. */
  duration_mismatch?: boolean;
  /** State of the latest conversion of a MinIO video (optimized MP4 or HLS; "" = never queued). */
  hls_status?: HlsStatus;
  /** Why the last conversion failed (safe to show). */
  hls_error?: string;
  /** The copy players get now: optimized MP4, HLS stream, or "" = the original upload. */
  playback_version?: "mp4" | "hls" | "";
  /** Qualities of that copy, e.g. ["1080p"] or ["360p", "480p", "720p"]. */
  hls_qualities?: string[];
  progress?: MaterialProgress | null;
}

export type HlsStatus = "" | "pending" | "processing" | "ready" | "failed";

/** Upload limits for videos — the same values the server enforces (course detail). */
export interface VideoUploadLimits {
  max_mb: number;
  formats: string[];
  /** The server reads the video length from the file, so entering it is optional. */
  detects_length?: boolean;
}

export interface Course {
  id: string;
  title: string;
  description: string;
  category: string;
  owner: PersonRef | null;
  trainer_name: string;
  has_thumbnail: boolean;
  duration_minutes: number | null;
  is_mandatory: boolean;
  is_active: boolean;
  start_date: string | null;
  deadline: string | null;
  assessment: { id: string; title: string; pass_percentage: number } | null;
  /** Videos don't block the assessment; passing the assessment completes the course. */
  videos_optional?: boolean;
  /** Mandatory only: clock-in is blocked once an assignment is past its due date and not completed. */
  block_clock_in?: boolean;
  auto_assign_new_joiners: boolean;
  new_joiner_deadline_days: number;
  new_joiner_branches: string[];
  new_joiner_departments: string[];
  archived: boolean;
  created_at: string;
  assigned_count?: number;
  completed_count?: number;
  material_count?: number;
  materials?: Material[];
  video_upload?: VideoUploadLimits;
}

export interface AssignmentRow {
  id: string;
  employee: PersonRef;
  course_id: string;
  course_title: string;
  status: TrainingStatus;
  source: string;
  due_date: string | null;
  assigned_at: string;
  started_at: string | null;
  completed_at: string | null;
  attempts_used: number;
  best_score_percent: number | null;
  assessment_passed: boolean | null;
  progress_percent?: number;
  /** The course blocks clock-in after the due date. */
  blocks_clock_in?: boolean;
}

export interface AssessmentState {
  required: boolean;
  title?: string;
  pass_percentage?: number;
  max_attempts?: number;
  attempts_used?: number;
  attempts_left?: number | null;
  time_limit_mins?: number | null;
  unlocked?: boolean;
  can_attempt?: boolean;
  /** Passed, and may retake to improve the score (best score kept, course stays completed). */
  can_retake?: boolean;
  /** false: the assessment has no questions and can't be taken. */
  has_questions?: boolean;
  /** The course start date while it is still in the future. */
  starts_on?: string | null;
  passed?: boolean | null;
  best_score_percent?: number | null;
  last_result?: { percentage: number; passed: boolean; score: number; max_score: number; submitted_at: string } | null;
}

export interface MyTraining extends AssignmentRow {
  progress_percent: number;
  material_count: number;
  course: Course;
  materials?: Material[];
  assessment?: AssessmentState;
  /** The course start date while it is still in the future (nothing opens before it). */
  starts_on?: string | null;
}

export const STATUS_LABEL: Record<TrainingStatus, string> = {
  assigned: "Assigned", in_progress: "In Progress", completed: "Completed", failed: "Failed Assessment",
  overdue: "Overdue",
};

export const STATUS_BADGE: Record<TrainingStatus, string> = {
  assigned: "badge badge-info", in_progress: "badge badge-primary", completed: "badge badge-success",
  failed: "badge badge-error", overdue: "badge badge-warn",
};

// ── Assign tab ───────────────────────────────────────────────────────────────

/** An employee in the Assign tab picker; `assignment` is set when they already have the course. */
export interface PickerPerson extends PersonRef {
  assignment?: { id: string; status: TrainingStatus } | null;
}

export interface AssignPicker {
  employees: PickerPerson[];
  departments: string[];
  branches: string[];
  /** Employees matching the search (the list shows at most `limit`). */
  total?: number;
  limit?: number;
  /** For the course: eligible employees in the assigner's scope, and how many of them already have it. */
  eligible_total?: number;
  already_assigned_total?: number;
}

/** Departments/branches and "all" preview: nothing is created. */
export interface AssignPreview { eligible: number; already_assigned: number; new: number }

const count = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** Employees that can still be ticked: shown in the list and not already assigned. */
export function selectablePeople(people: PickerPerson[]): PickerPerson[] {
  return people.filter(p => !p.assignment);
}

/** "2 new employees selected · 4 already assigned" (Selected employees mode). */
export function peopleSummary(newSelected: number, alreadyAssigned: number): string {
  const parts = [newSelected ? `${count(newSelected, "new employee")} selected` : "No new employees selected"];
  if (alreadyAssigned) parts.push(`${alreadyAssigned} already assigned`);
  return parts.join(" · ");
}

/** "12 eligible · 4 already assigned · 8 new" (Departments/branches and All modes). */
export function previewSummary(p: AssignPreview): string {
  return `${count(p.eligible, "eligible employee")} · ${p.already_assigned} already assigned · ${p.new} new`;
}

/** Why the assign buttons are disabled for a preview ("" = assigning is possible). */
export function previewBlockReason(p: AssignPreview): string {
  if (p.eligible === 0) return "No eligible employees match this choice.";
  if (p.new === 0) {
    return p.eligible === 1 ? "This employee already has the course — nothing new to assign."
      : `All ${p.eligible} eligible employees already have this course — nothing new to assign.`;
  }
  return "";
}

export const MATERIAL_ICON: Record<MaterialType, string> = {
  video: "ti-video", document: "ti-file-text", external_video: "ti-brand-youtube",
};

export function materialKindLabel(m: Pick<Material, "material_type" | "file_format" | "provider">): string {
  if (m.material_type === "document") return (m.file_format || "document").toUpperCase();
  if (m.material_type === "video") return "Video";
  return m.provider === "youtube" ? "YouTube" : m.provider === "vimeo" ? "Vimeo" : "Video link";
}

export function formatDuration(seconds: number | null | undefined): string {
  if (!seconds || seconds <= 0) return "";
  const s = Math.round(seconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  if (h) return `${h}h ${m}m`;
  if (m) return sec ? `${m}m ${sec}s` : `${m}m`;
  return `${sec}s`;
}

export function formatBytes(bytes: number): string {
  if (!bytes) return "";
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** What the employee still has to do for one material. */
export function materialHint(m: Material): string {
  const p = m.progress;
  if (p?.completed_at) return "Completed";
  if (m.material_type === "document") {
    if (!p?.opened_at) return "Open the document, then confirm you have read it";
    return m.min_view_seconds ? `Confirm after reading (minimum ${formatDuration(m.min_view_seconds)})` : "Confirm you have read it";
  }
  if (m.is_tracked) {
    const total = p?.duration_seconds || m.duration_seconds;
    const watched = p?.watched_seconds ?? 0;
    return total ? `Watched ${Math.min(100, Math.round((watched / total) * 100))}% — completes at 90%`
      : "Video length not set — ask HR";
  }
  return m.allow_manual_completion ? "Watch it, then confirm" : "Progress can't be tracked for this video — ask HR";
}

export function canConfirm(m: Material): boolean {
  if (m.progress?.completed_at || !m.progress?.opened_at) return false;
  if (m.material_type === "document") return true;
  return !m.is_tracked && m.allow_manual_completion;
}

export function secondsUntilConfirm(m: Material, now: number = Date.now()): number {
  if (m.material_type !== "document" || !m.progress?.opened_at || !m.min_view_seconds) return 0;
  const opened = Date.parse(m.progress.opened_at);
  return Math.max(0, Math.ceil(m.min_view_seconds - (now - opened) / 1000));
}

// ── External links (mirrors apps/training/validation.py; the server decides) ──

const YT_ID = /^[A-Za-z0-9_-]{11}$/;

export function parseVideoLink(raw: string): { provider: Provider; id: string } | { error: string } {
  const url = raw.trim();
  if (!url) return { error: "Paste the video link." };
  let u: URL;
  try { u = new URL(url); } catch { return { error: "That is not a valid link." }; }
  if (u.protocol !== "https:") return { error: "Only secure https:// links are allowed." };
  if (u.username || u.password) return { error: "Links with a user name or password are not allowed." };
  const host = u.hostname.toLowerCase();
  if (host === "localhost" || /^\d+\.\d+\.\d+\.\d+$/.test(host) || host.startsWith("[") || !host.includes("."))
    return { error: "The link must point to a public website." };
  if (host === "youtu.be" || /(^|\.)youtube(-nocookie)?\.com$/.test(host)) {
    let id = "";
    if (host === "youtu.be") id = u.pathname.split("/")[1] ?? "";
    else if (u.pathname === "/watch") id = u.searchParams.get("v") ?? "";
    else {
      const parts = u.pathname.split("/").filter(Boolean);
      if (["embed", "shorts", "live", "v"].includes(parts[0] ?? "")) id = parts[1] ?? "";
    }
    return YT_ID.test(id) ? { provider: "youtube", id } : { error: "That YouTube link has no valid video id." };
  }
  if (/(^|\.)vimeo\.com$/.test(host)) {
    const id = u.pathname.split("/").find(p => /^\d+$/.test(p)) ?? "";
    return id ? { provider: "vimeo", id } : { error: "That Vimeo link has no video id." };
  }
  if (/\.(mp4|webm|m4v)$/i.test(u.pathname)) return { provider: "direct", id: "" };
  return { error: "Supported links: YouTube, Vimeo, or a direct https link to an .mp4 / .webm file." };
}

export function embedUrl(m: Pick<Material, "provider" | "embed_id" | "external_url">, origin = ""): string {
  if (m.provider === "youtube")
    return `https://www.youtube-nocookie.com/embed/${m.embed_id}?enablejsapi=1&rel=0${origin ? `&origin=${encodeURIComponent(origin)}` : ""}`;
  if (m.provider === "vimeo") return `https://player.vimeo.com/video/${m.embed_id}`;
  return m.external_url;
}

/** Same-origin, cookie-authenticated file URL (the API checks access). */
export function fileUrl(materialId: string): string {
  return `${API_BASE}/training/materials/${materialId}/file/`;
}

// ── Upload limits (server enforces its own, configurable, limits) ──

export const DOC_EXTENSIONS = [".pdf", ".pptx", ".docx"];
export const VIDEO_EXTENSIONS = [".mp4", ".webm", ".m4v"];

/** File extensions for the allowed video formats ("mp4" also covers .m4v). */
export function videoExtensions(formats?: string[]): string[] {
  if (!formats?.length) return VIDEO_EXTENSIONS;
  return VIDEO_EXTENSIONS.filter(ext => formats.includes(ext === ".webm" ? "webm" : "mp4"));
}

/** "MP4" / "MP4, WebM" */
export function videoFormatsLabel(formats?: string[]): string {
  return videoExtensions(formats).includes(".webm") ? "MP4, WebM" : "MP4";
}

export function uploadError(file: File | null, kind: "document" | "video", maxMb: number,
                            videoFormats?: string[]): string {
  if (!file) return kind === "video" ? "Choose a video." : "Choose a file.";
  const ext = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
  const allowed = kind === "video" ? videoExtensions(videoFormats) : DOC_EXTENSIONS;
  if (!allowed.includes(ext))
    return kind === "video"
      ? (allowed.includes(".webm") ? "Upload an MP4 or WebM video." : "Upload an MP4 video (H.264 video with AAC audio).")
      : "Upload a PDF, PowerPoint (.pptx) or Word (.docx) file.";
  if (file.size === 0) return "The file is empty.";
  if (file.size > maxMb * 1024 * 1024) return `The file must be ${maxMb} MB or smaller.`;
  return "";
}

// ── Video length (required for tracked videos; the browser's value is never trusted) ──

/** Videos whose playback is tracked need their length from HR. */
export function needsVideoLength(kind: MaterialType, provider: Provider | null): boolean {
  if (kind === "video") return true;
  return kind === "external_video" && (provider === "youtube" || provider === "direct");
}

/** Minutes + seconds fields → seconds (0 when empty or invalid). */
export function videoLengthSeconds(minutes: string, seconds: string): number {
  const m = Number(minutes || 0), s = Number(seconds || 0);
  if (!Number.isInteger(m) || !Number.isInteger(s) || m < 0 || s < 0 || s > 59) return 0;
  return m * 60 + s;
}

/** "12:30" or "12" (minutes) → seconds; null when invalid. */
export function parseVideoLength(text: string): number | null {
  const t = text.trim();
  const m = /^(\d{1,4})(?::([0-5]?\d))?$/.exec(t);
  if (!m) return null;
  const total = Number(m[1]) * 60 + Number(m[2] ?? 0);
  return total > 0 ? total : null;
}

/** ISO date (yyyy-mm-dd) → "05 Dec 2026". */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(`${iso}T00:00:00`);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" });
}

/** Today as yyyy-mm-dd in local time. */
export function todayIso(now: Date = new Date()): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())}`;
}

export interface CourseForm {
  title: string; description: string; category: string; trainer_name: string;
  duration_minutes: string; is_mandatory: boolean; is_active: boolean;
  start_date: string; deadline: string; assessment: string; videos_optional: boolean;
  block_clock_in: boolean;
  auto_assign_new_joiners: boolean; new_joiner_deadline_days: string;
  new_joiner_branches: string[]; new_joiner_departments: string[];
}

export function courseToForm(c?: Course | null): CourseForm {
  return {
    title: c?.title ?? "", description: c?.description ?? "", category: c?.category ?? "",
    trainer_name: c?.trainer_name ?? "", duration_minutes: c?.duration_minutes ? String(c.duration_minutes) : "",
    is_mandatory: c?.is_mandatory ?? false, is_active: c?.is_active ?? true,
    start_date: c?.start_date ?? "", deadline: c?.deadline ?? "", assessment: c?.assessment?.id ?? "",
    videos_optional: c?.videos_optional ?? false,
    block_clock_in: c?.block_clock_in ?? false,
    auto_assign_new_joiners: c?.auto_assign_new_joiners ?? false,
    new_joiner_deadline_days: String(c?.new_joiner_deadline_days ?? 30),
    new_joiner_branches: c?.new_joiner_branches ?? [], new_joiner_departments: c?.new_joiner_departments ?? [],
  };
}

export function validateCourse(f: CourseForm): Record<string, string> {
  const e: Record<string, string> = {};
  if (!f.title.trim()) e.title = "Give the course a title.";
  if (f.duration_minutes && !/^\d+$/.test(f.duration_minutes)) e.duration_minutes = "Enter whole minutes.";
  if (f.start_date && f.deadline && f.deadline < f.start_date) e.deadline = "The deadline must be on or after the start date.";
  const days = Number(f.new_joiner_deadline_days);
  if (f.auto_assign_new_joiners && (!Number.isInteger(days) || days < 0 || days > 365))
    e.new_joiner_deadline_days = "Enter 0–365 days.";
  if (f.videos_optional && !f.assessment)
    e.videos_optional = "Link an assessment — employees complete the course by passing it.";
  if (f.block_clock_in && !f.is_mandatory)
    e.block_clock_in = "Only a mandatory course can block clock-in.";
  return e;
}

export function courseFormPayload(f: CourseForm, canLinkAssessment: boolean): Record<string, unknown> {
  const out: Record<string, unknown> = {
    title: f.title.trim(), description: f.description, category: f.category, trainer_name: f.trainer_name,
    duration_minutes: f.duration_minutes || null, is_mandatory: f.is_mandatory, is_active: f.is_active,
    start_date: f.start_date || null, deadline: f.deadline || null,
    videos_optional: f.videos_optional,
    block_clock_in: f.is_mandatory && f.block_clock_in,
    auto_assign_new_joiners: f.auto_assign_new_joiners,
    new_joiner_deadline_days: Number(f.new_joiner_deadline_days) || 0,
    new_joiner_branches: f.new_joiner_branches, new_joiner_departments: f.new_joiner_departments,
  };
  if (canLinkAssessment) out.assessment = f.assessment || null;
  return out;
}

// ── Signed video links (MinIO) ──
// A signed link expires (30 min by default); when playback then fails the player asks for a
// new link and continues where it was. Limited to a few attempts in a row without playback in
// between, so a broken video can never loop.
export const MAX_VIDEO_REFRESHES = 3;

export function shouldRefreshVideo(failuresInARow: number, storage: Material["video_storage"]): boolean {
  return storage === "minio" && failuresInARow < MAX_VIDEO_REFRESHES;
}

// ── HLS streaming (MinIO videos) ──
// The master playlist is served by the API (same access check as the MP4); its quality playlists
// are listed relative to it, and their segments are short-lived signed storage links. When links
// expire the player reloads the playlists and continues from the same position; if the stream
// can't be played at all it falls back to the original MP4.

/** The stream's master playlist. `attempt` busts caches when a native (Safari) player reloads it. */
export function hlsMasterUrl(materialId: string, attempt = 0): string {
  const url = `${API_BASE}/training/materials/${materialId}/hls/master.m3u8`;
  return attempt > 0 ? `${url}?r=${attempt}` : url;
}

/** Reloads of the stream in a row without successful playback, before falling back to the MP4. */
export const MAX_HLS_RECOVERIES = 3;

/** A request for a playlist or segment was refused: an expired signed link (403/400) or session (401). */
export function isExpiredLinkStatus(code: number | null | undefined): boolean {
  return code === 400 || code === 401 || code === 403;
}

export interface QualityOption { value: number; label: string }

/** "Auto" plus one entry per stream level (hls.js level index), named by the short side ("480p"). */
export function qualityMenu(levels: { width: number; height: number }[]): QualityOption[] {
  const named = levels.map((l, i) => ({ value: i, label: `${Math.min(l.width, l.height)}p` }));
  return [{ value: -1, label: "Auto" }, ...named];
}

/** HR: what the streaming copy of a video is doing (null = not applicable). */
export function streamingStatus(m: Material): { label: string; tone: "info" | "success" | "error" } | null {
  if (m.material_type !== "video" || m.video_storage !== "minio") return null;
  const q = m.hls_qualities?.filter(Boolean).length ? ` (${m.hls_qualities.filter(Boolean).join(", ")})` : "";
  // What plays now: a published copy keeps playing while a later conversion is queued, running or failed.
  const copy = m.playback_version === "mp4" ? `the optimized version${q}`
    : m.playback_version === "hls" ? `the stream${q}` : "";
  const meanwhile = copy ? ` — plays ${copy} meanwhile` : "";
  switch (m.hls_status) {
    case "pending":    return { label: `Optimizing: queued${meanwhile}`, tone: "info" };
    case "processing": return { label: `Optimizing…${meanwhile}`, tone: "info" };
    case "failed":     return copy
      ? { label: `Re-optimization failed — still plays ${copy}`, tone: "error" }
      : { label: "Optimization failed — plays the original upload", tone: "error" };
    default:
      if (m.playback_version === "mp4") return { label: `Optimized${q}`, tone: "success" };
      if (m.playback_version === "hls") return { label: `Streaming${q}`, tone: "success" };
      return null;
  }
}

/** Any video still waiting for / in conversion (HR list refreshes until they settle). */
export function conversionInProgress(materials: Material[]): boolean {
  return materials.some(m => m.hls_status === "pending" || m.hls_status === "processing");
}

/** Where to continue after a new link loads: the last position, unless it is at (or past) the end. */
export function resumePosition(last: number, duration: number | null): number {
  if (!Number.isFinite(last) || last <= 0) return 0;
  if (duration && Number.isFinite(duration) && last >= duration - 0.5) return 0;
  return last;
}

/** The sign-in could not be renewed before an upload (session ended, or no connection). */
export function sessionRefreshMessage(err: unknown): string {
  const res = (err as { response?: unknown })?.response;
  const known = err instanceof Error && /session has expired/i.test(err.message);
  return res || known ? "Your session has expired. Please sign in again, then upload the video."
                      : "Couldn't reach the server. Check your connection and try again.";
}

export function apiError(err: unknown, fallback: string): string {
  return (err as { response?: { data?: { message?: string } } })?.response?.data?.message || fallback;
}

/** A clear reason when a file upload fails before the server could answer with its own message. */
/** One entry of GET /training/assessments/ (all of the company's assessments). */
export interface AssessmentOption {
  id: string; title: string; questions: number; pass_percentage: number;
  /** Can be linked (active, at least one MCQ question); otherwise `reason` says why not. */
  eligible?: boolean; reason?: string;
}

/** Picker entries for a course's assessment: none, the linkable ones, the course's current one if it no longer
 *  qualifies (kept selectable), then the rest — listed, not selectable, with the reason. No count limit. */
export function assessmentPickerOptions(
  list: AssessmentOption[] | null | undefined,
  current: { id: string; title: string } | null | undefined,
): { value: string; label: string; sublabel?: string; disabled?: boolean; group?: string }[] {
  const all = list ?? [];
  const linkable = all.filter(a => a.eligible !== false);
  const notLinkable = all.filter(a => a.eligible === false && a.id !== current?.id);
  const qs = (a: AssessmentOption) => `${a.questions} question${a.questions === 1 ? "" : "s"} · pass ${a.pass_percentage}%`;
  return [
    { value: "", label: "— No assessment —" },
    ...(current && !linkable.some(a => a.id === current.id)
      ? [{ value: current.id, label: current.title, sublabel: "Currently linked" }] : []),
    ...linkable.map(a => ({ value: a.id, label: a.title, sublabel: qs(a) })),
    ...notLinkable.map(a => ({ value: a.id, label: a.title, sublabel: a.reason || "Can't be linked", disabled: true,
                               group: "Not available yet" })),
  ];
}

/** The add-material form as the Materials step's buttons see it. */
export interface PendingMaterialForm {
  /** Something was entered that hasn't been added to the course yet. */
  dirty: boolean;
  /** An Add Material request (upload) is in progress. */
  busy: boolean;
  title: string;
  /** Adds the form's material; true when it was saved. */
  submit: () => Promise<boolean>;
}

export type MaterialsLeaveAction = "continue" | "close";
export type MaterialsLeavePrompt = "uploading" | "unsaved" | "empty" | null;

/** Which confirmation leaving the Materials step needs (null = none). Materials stay optional —
 *  a course without any only asks before Continue, it is never blocked. */
export function materialsLeavePrompt(
  action: MaterialsLeaveAction,
  form: Pick<PendingMaterialForm, "dirty" | "busy"> | null | undefined,
  materialCount: number,
): MaterialsLeavePrompt {
  if (form?.busy) return "uploading";
  if (form?.dirty) return "unsaved";
  if (action === "continue" && materialCount === 0) return "empty";
  return null;
}

export function uploadFailureMessage(err: unknown, maxMb: number): string {
  const res = (err as { response?: { status?: number; data?: { message?: string } } })?.response;
  if (res?.status === 401) return "Your sign-in expired while the file was uploading. Please try again.";
  if (res?.data?.message) return res.data.message;
  if (!res) return "The upload was interrupted. Check your connection and try again.";
  if (res.status === 413) return `The file is larger than the server accepts (max ${maxMb} MB).`;
  if (res.status === 502 || res.status === 503 || res.status === 504)
    return "The server took too long to save the file. Please try again.";
  return "Failed to add the material.";
}
