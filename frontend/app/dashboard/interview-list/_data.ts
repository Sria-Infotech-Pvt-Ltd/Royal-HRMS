import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";

// ─── Types ────────────────────────────────────────────────────────────────────

export interface CandidateDocument {
  id: number;
  document_type: string;
  document_type_display: string;
  file_url: string;
  file_name: string;
  file_size?: number;
}

export type CandidateStatus =
  | "pending"
  | "screening"
  | "interview_scheduled"
  | "interview_done"
  | "selected"
  | "offer_sent"
  | "rejected"
  | "converted";

export type InterviewMode = "in_person" | "video_call" | "phone";
export type LogType       = "success" | "error" | "info" | "warn";

export interface CandidateLog {
  id:          number;
  log_type:    LogType;
  title:       string;
  description: string;
  created_at:  string;
}

export type InterviewResult = "" | "pending" | "passed" | "failed" | "on_hold" | "no_show";

/** One interview round (Interview History). */
export interface CandidateInterviewRound {
  id:                     number;
  round_no:               number;
  position_applied:       string;
  interview_date:         string | null;
  interview_time:         string | null;
  interviewer:            string | null;
  interviewer_name:       string;
  interview_mode:         InterviewMode | "";
  interview_mode_display: string;
  meeting_link:           string;
  result:                 InterviewResult;
  result_display:         string;
  feedback:               string;
  remarks:                string;
  is_closed:              boolean;
  created_by_name:        string;
  created_at:             string;
  updated_at:             string;
}

export interface Branch {
  id:          number;
  branch_name: string;
  branch_code: string;
  status:      string;
}

export type AssessmentStatus = "pending" | "complete";

/** How the candidate entered the Interview List ('' = not recorded, older records). */
export type CandidateSource = "" | "manual" | "bulk_import" | "referral" | "public_link";

export interface Candidate {
  id:                       number;
  name:                     string;
  email:                    string;
  phone:                    string;
  position_applied:         string;
  branch:                   number | null;
  branch_name:              string;
  interview_date:           string | null;
  interview_time:           string | null;
  interviewer:              string | null;
  interviewer_name:         string;
  interview_mode:           InterviewMode;
  meeting_link:             string;
  notes:                    string;
  status:                   CandidateStatus;
  referral_by:              number | null;
  referral_by_name:         string;
  details_filled:           boolean;
  hr_approved:              boolean;
  portal_credentials_sent:  boolean;
  portal_user:              string | null;
  assessment_status:        AssessmentStatus | null;
  added_by_name:            string;
  source?:                  CandidateSource;
  source_display?:          string;
  created_at:               string;
  updated_at:               string;
  logs?:                    CandidateLog[];
  interviews?:              CandidateInterviewRound[];
  documents?:               CandidateDocument[];
}

export interface CandidateEmail {
  id:                 number;
  template_used:      string;
  subject:            string;
  to_email:           string;
  status:             "sent" | "failed";
  sent_by_name:       string;
  sent_at:            string;
  candidate:          number;
  candidate_name:     string;
  candidate_position: string;
}

export interface EmailTemplate {
  id:                  number;
  name:                string;
  display_name:        string;
  subject:             string;
  body:                string;
  available_variables: string[];
  is_active:           boolean;
}

export interface BulkImportError {
  row:     number;
  field:   string;
  message: string;
}

export interface BulkImportResult {
  imported: number;
  failed:   number;
  errors:   BulkImportError[];
}

export interface RecruitmentStats {
  total:          number;
  pending:        number;
  selected:       number;
  rejected:       number;
  pending_review: number;
}

export interface PaginatedCandidates {
  count:          number;
  page:           number;
  page_size:      number;
  total_pages:    number;
  status_choices: { value: CandidateStatus; label: string }[];
  source_choices?: { value: CandidateSource; label: string }[];
  results:        Candidate[];
}

// ─── API helpers ──────────────────────────────────────────────────────────────

export const RECRUITMENT_API = {
  stats:       () =>
    clientApi.get<{ data: RecruitmentStats }>(API.recruitment.stats),
  list:        (params?: { status?: string; search?: string; branch?: number; page?: number; source?: CandidateSource }) =>
    clientApi.get<{ data: PaginatedCandidates }>(API.recruitment.candidates, { params }),
  create:      (body: Partial<Candidate>) =>
    clientApi.post<{ data: Candidate }>(API.recruitment.candidates, body),
  detail:      (id: number) =>
    clientApi.get<{ data: Candidate }>(API.recruitment.detail(id)),
  getStatuses: () =>
    clientApi.get<{ data: { value: CandidateStatus; label: string }[] }>(API.recruitment.status),
  setStatus:   (id: number, body: { status: CandidateStatus; remarks?: string; template_name?: string; extra_context?: Record<string, string> }) =>
    clientApi.patch<{ data: Candidate }>(API.recruitment.candidateStatus(id), body),
  hrDecision:  (id: number, body: {
    decision:       "approve" | "reject";
    remarks?:       string;
    template_name?: string;
    extra_context?: Record<string, string>;
  }) =>
    clientApi.patch<{ data: Candidate }>(API.recruitment.hrDecision(id), body),
  reviewList:     () =>
    clientApi.get<{ data: PaginatedCandidates }>(API.recruitment.review),
  emailTemplates: () =>
    clientApi.get<{ data: { results: Record<string, EmailTemplate[]> } }>(API.settings.emailTemplates),
  emailLogs:      (params?: { search?: string }) =>
    clientApi.get<{ data: CandidateEmail[] }>(API.recruitment.emailLogs, { params }),
  sendPortalLogin: (id: number) =>
    clientApi.post<{ message: string }>(API.recruitment.sendPortalLogin(id)),
  resendPortalLogin: (id: number) =>
    clientApi.post<{ message: string }>(API.recruitment.resendPortalLogin(id)),
  sendEmail: (id: number, body: { template_name: string; extra_context?: Record<string, string> }) =>
    clientApi.post<{ success: boolean; message: string; data: null }>(API.recruitment.sendEmail(id), body),
  interviews: (id: number) =>
    clientApi.get<{ data: CandidateInterviewRound[] }>(API.recruitment.interviews(id)),
  scheduleNext: (id: number, body: {
    interview_date: string; interview_time: string | null; interview_mode: InterviewMode;
    meeting_link: string; interviewer: string | null;
    previous_result?: InterviewResult; previous_feedback?: string; previous_remarks?: string;
  }) =>
    clientApi.post<{ data: Candidate }>(API.recruitment.interviews(id), body),
  updateRound: (id: number, roundId: number, body: { result?: InterviewResult; feedback?: string; remarks?: string }) =>
    clientApi.patch<{ data: CandidateInterviewRound }>(API.recruitment.interviewRound(id, roundId), body),
  reopen: (id: number, body: { position_applied: string; branch: number | null; remarks: string }) =>
    clientApi.post<{ data: Candidate }>(API.recruitment.reopen(id), body),
  update: (id: number, body: Partial<Pick<Candidate, "name" | "branch" | "interview_date" | "interview_time" | "interview_mode" | "meeting_link" | "interviewer" | "position_applied" | "notes">> & { extra_context?: Record<string, string> }) =>
    clientApi.patch<{ data: Candidate }>(API.recruitment.detail(id), body),
};

// ─── Helpers ──────────────────────────────────────────────────────────────────

export const MODE_LABELS: Record<InterviewMode, string> = {
  in_person:  "In-Person",
  video_call: "Video Call",
  phone:      "Phone",
};

export function fmtDate(iso: string | null): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

export function fmtDateTime(iso: string): string {
  return new Date(iso).toLocaleString("en-IN", {
    day: "numeric", month: "short", year: "numeric",
    hour: "2-digit", minute: "2-digit",
  });
}

// ─── Interview timing ─────────────────────────────────────────────────────────
// interview_date / interview_time are IST values; these mirror the backend's
// _interview_not_yet_held / _interview_schedule_passed (recruitment/views.py),
// which stay the final check.

const IST_FORMAT = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
});

/** Current IST date ("YYYY-MM-DD") and time ("HH:MM:SS"). */
export function istNow(now: Date = new Date()): { date: string; time: string } {
  const p = Object.fromEntries(IST_FORMAT.formatToParts(now).map(x => [x.type, x.value]));
  return { date: `${p.year}-${p.month}-${p.day}`, time: `${p.hour}:${p.minute}:${p.second}` };
}

const fullTime = (t: string) => (t.length === 5 ? `${t}:00` : t.slice(0, 8));

/** No interview recorded, or it is still ahead. A date of today with no time counts as held. */
export function interviewNotYetHeld(date: string | null, time: string | null, now?: Date): boolean {
  if (!date) return true;
  const ist = istNow(now);
  const d = date.slice(0, 10);
  if (d !== ist.date) return d > ist.date;
  return !!time && fullTime(time) > ist.time;
}

/** The recorded interview date / time is already behind us — no invitation email goes out. */
export function interviewSchedulePassed(date: string | null, time: string | null, now?: Date): boolean {
  if (!date) return false;
  const ist = istNow(now);
  const d = date.slice(0, 10);
  if (d !== ist.date) return d < ist.date;
  return !!time && fullTime(time) <= ist.time;
}

export type InterviewSchedule = Pick<Candidate, "interview_date" | "interview_time">;

/** The schedule from a status change refused with code "interview_not_yet_held", else null. */
export function notYetHeldSchedule(err: unknown): InterviewSchedule | null {
  const data = (err as { response?: { data?: { data?: { code?: string } & InterviewSchedule } } })
    ?.response?.data?.data;
  return data?.code === "interview_not_yet_held"
    ? { interview_date: data.interview_date ?? null, interview_time: data.interview_time ?? null }
    : null;
}

export const INTERVIEW_RESULT_LABELS: Record<InterviewResult, string> = {
  "":      "Not recorded",
  pending: "Awaiting result",
  passed:  "Passed",
  failed:  "Not cleared",
  on_hold: "On hold",
  no_show: "No show",
};

/** Id of the existing candidate in a duplicate-email refusal — sent only to users who may open it. */
export function existingCandidateId(err: unknown): number | null {
  const data = (err as { response?: { data?: { data?: { existing_candidate_id?: number } } } })
    ?.response?.data?.data;
  return typeof data?.existing_candidate_id === "number" ? data.existing_candidate_id : null;
}

export function initials(name: string): string {
  return name.split(" ").map(w => w[0]).join("").toUpperCase().slice(0, 2);
}
