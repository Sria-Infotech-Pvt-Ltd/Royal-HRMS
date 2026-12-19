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
  employeeCode: string;
  name: string;
  isEnabled: boolean;
  mode: "shadow" | "live" | null;
  monitoringBranchId: number | null;
  deviceState: SmartGeoDeviceState;
  codeRequestedAt: string | null; // set while the employee is waiting for HR to give a new phone code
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
