// Smart Geo Attendance: the HR screen (Settings -> Smart Geo). Shapes match backend apps/auto_attendance/services/admin_branch_ops.py
// and admin_ops.py. The employee id is a UUID string; the branch id is a whole number.

/** The phone registration of one employee, as the server reports it. */
export type SmartGeoDeviceState = "none" | "active" | "suspended" | "revoked";

export interface SmartGeoSettings {
  isEnabled: boolean;
}

export interface SmartGeoBranch {
  branchId: number;
  name: string;
  isActive: boolean;
  /** The branch has a usable geofence (coordinates, radius and the geofencing switch). Without one nobody can be switched on. */
  hasGeofence: boolean;
  employeeCount: number;
  enabledCount: number;
}

export interface SmartGeoBranchList {
  branches: SmartGeoBranch[];
}

export interface SmartGeoEmployee {
  employeeId: string;
  profilePhotoUrl?: string | null;
  employeeCode: string;
  name: string;
  branchId: number | null;
  branchName: string;
  isEnabled: boolean;
  mode: "shadow" | "live" | null;
  monitoringBranchId: number | null;
  deviceState: SmartGeoDeviceState;
  codeRequestedAt: string | null; // set while the employee is waiting for HR to give a new phone code
  /** Why the employee asked for a new code (their own free text: show as plain text only). Null when there is no open request. */
  codeRequestReason?: string | null;
  /** A phone code was made for this person and has not expired or been used. */
  codePending: boolean;
  /** Where the phone-code email stands: sent, failed, no address on file, or never emailed. */
  codeEmail: { status: "sent" | "failed" | "no_email" | "not_emailed"; at: string | null };
}

export interface SmartGeoEmployeePage {
  count: number;
  page: number;
  page_size: number;
  total_pages: number;
  results: SmartGeoEmployee[];
}

export type SmartGeoOutcome = "updated" | "unchanged" | "failed";

/** What happened to the phone code of one person when HR chose "Turn on and email codes". */
export type SmartGeoCodeStatus = "emailed" | "email_failed" | "no_email" | "failed" | "has_phone" | "code_pending";

export interface SmartGeoBulkResult {
  branchId: number;
  isEnabled: boolean;
  updated: number;
  unchanged: number;
  failed: number;
  /** Present only when codes were requested. */
  codesEmailed?: number;
  codesSkipped?: number;
  codesNeedYou?: number;
  results: { employeeId: string; outcome: SmartGeoOutcome; code: string; codeStatus?: SmartGeoCodeStatus }[];
}

export interface SmartGeoEnrollment {
  /** Shown once. Never stored or logged by the screen. */
  enrollmentCode: string;
  enrollmentExpiresAt: string;
  /** Whether the server could email the code to the employee. Absent when no email was requested. */
  emailStatus?: "sent" | "failed" | "no_email";
}

/** Roll-out counts for one branch, or for every branch the manager may manage when branchId is null. */
export interface SmartGeoSummary {
  branchId: number | null;
  people: number;
  switchedOn: number;
  switchedOff: number;
  /** Of the people switched on. */
  phone: { registered: number; suspended: number; codeWaiting: number; noPhone: number };
  /** Of the people switched on who still have no phone: where their code email stands. */
  codeEmail: { emailed: number; failed: number; noAddress: number; notEmailed: number };
  /** Only on the all-branches summary: the same counts for each branch. */
  byBranch?: SmartGeoBranchSummary[];
}

export interface SmartGeoBranchSummary extends Omit<SmartGeoSummary, "byBranch"> {
  name: string;
  isActive: boolean;
  hasGeofence: boolean;
}

/** One stay at the office (INSIDE) or time away between two stays (OUTSIDE). An open one has started and not ended: endAt is null. */
export interface SmartGeoPeriod {
  kind: "INSIDE" | "OUTSIDE";
  startAt: string;
  endAt: string | null;
  seconds: number;
  confidence: string | null;
  isOpen: boolean;
}

/** One employee-day from the server: no coordinates, evidence only while the person is in shadow mode. */
export interface SmartGeoDay {
  workingDate: string;
  /** False means nothing was recorded. That is not an absence. */
  hasData: boolean;
  status: string;
  reviewRequired: boolean;
  currentState: "INSIDE" | "OUTSIDE" | "UNKNOWN";
  firstInAt: string | null;
  lastOutAt: string | null;
  timesIn: number;
  timesOut: number;
  periods: SmartGeoPeriod[];
  totals: { confirmedSeconds: number; observedSeconds: number; unverifiedSeconds: number; outsideSeconds: number };
  officialAttendanceNotice: string;
}

/** The signed-in employee's own Smart Geo state; only `feature` is used by the day card. */
export interface SmartGeoMyConfig {
  feature: string;
}

/** Live mode: the company-wide state (backend services/live_admin.py::settings_view). */
export interface SmartGeoLiveSettings {
  featureEnabled: boolean;
  liveEnabled: boolean;
  /** The daily face check covers Smart Geo punches. Live mode needs it. Changed by the face policy owner, not on this screen. */
  faceCoversAuto: boolean;
  readyForLive: boolean;
}

export interface SmartGeoPage<Row> {
  count: number;
  page: number;
  page_size: number;
  total_pages: number;
  results: Row[];
}

export interface SmartGeoPilotRow { employeeId: string; name: string; branchId: number | null; since: string }
export interface SmartGeoHeldRow {
  employeeId: string; name: string; date: string; reason: "REVIEW_REQUIRED" | "NOT_WRITTEN_YET";
  firstVerifiedInAt: string | null; latestOutAt: string | null;
}
export interface SmartGeoDriftRow {
  employeeId: string; name: string; date: string; punchType: string; note: string; officialTime: string; detectedAt: string;
}
