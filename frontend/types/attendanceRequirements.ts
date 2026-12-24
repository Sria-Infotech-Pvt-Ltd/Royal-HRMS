// "Requirements before marking attendance". Shapes match the backend answers under /api/attendance/requirements/.
// Dates are "YYYY-MM-DD" strings; ids are UUID strings.

export type RequirementMode = "off" | "warn" | "block";

/** One requirement as the signed-in employee sees it. */
export interface MyRequirement {
  key: string;
  label: string;
  /** Where the employee goes to finish it (an app path). */
  fixUrl: string;
  mode: RequirementMode;
  isMet: boolean;
  isWaived: boolean;
  /** Not met, not waived, and attendance is paused because of it right now. */
  isBlocking: boolean;
  deadline: string | null;
  blockFrom: string | null;
  /** A requirement HR created: the employee confirms `statement` instead of finishing something elsewhere. */
  isConfirmable?: boolean;
  statement?: string;
}

export interface MyRequirements {
  items: MyRequirement[];
  isBlocked: boolean;
  hasWarning: boolean;
}

/** One requirement as HR sets it up. */
export interface RequirementSetting {
  key: string;
  label: string;
  mode: RequirementMode;
  blockFrom: string | null;
  deadline: string | null;
  appliesToCount: number;
  unmetCount: number;
  /** Set for requirements HR created; the built-in ones are fixed. */
  isCustom?: boolean;
  id?: string;
  statement?: string;
  scope?: CustomRequirementScope;
  /** Names for scope.employees, so the form can show who was picked. */
  scopeEmployees?: RequirementEmployee[];
}

/** Who a custom requirement applies to. An empty or missing list means no narrowing on that; all empty = everyone. */
export interface CustomRequirementScope {
  branches?: string[];
  orgUnits?: string[];
  designations?: string[];
  /** Named people (user ids). */
  employees?: string[];
}

/** A person HR can pick for a requirement. */
export interface RequirementEmployee {
  id: string;
  name: string;
  code: string;
}

export interface CustomRequirementInput {
  label: string;
  statement: string;
  scope: CustomRequirementScope;
}

export interface RequirementOptions {
  branches: { id: string; name: string }[];
  orgUnits: { id: string; name: string }[];
  designations: string[];
}

export interface RequirementSettingsPayload {
  items: RequirementSetting[];
  /** Plain-language list of what these rules never block. */
  notGated?: string[];
  /** False for view-only users. When the server sends nothing, the buttons stay and a 403 is explained. */
  canEdit?: boolean;
  /** Whether this person may waive people (a separate permission from editing). */
  canWaive?: boolean;
}

/** What is sent back when HR saves. */
export interface RequirementSettingInput {
  key: string;
  mode: RequirementMode;
  blockFrom: string | null;
  deadline: string | null;
}

export interface RequirementReportRow {
  employeeId: string;
  employeeCode: string;
  fullName: string;
  profilePhotoUrl: string | null;
  missing: string[];
  waived: string[];
  /** Needed to undo a waiver. Optional until the server sends it with the report. */
  waivers?: { key: string; waiverId: string }[];
}

export interface RequirementPage<Row> {
  count: number;
  next: string | null;
  previous: string | null;
  results: Row[];
}

export interface RequirementWaiverInput {
  employeeId: string;
  key: string;
  reason: string;
  expiresOn: string | null;
}

export interface BlockedAttempt {
  id: string;
  employeeCode: string;
  fullName: string;
  attemptedAt: string;
  punchType: string;
  source: string;
  missing: string[];
}

export interface RequirementWaiver {
  id: string;
  employeeCode: string;
  fullName: string;
  key: string;
  label: string;
  reason: string;
  waivedBy: string;
  createdAt: string;
  expiresOn: string | null;
  revokedAt: string | null;
  revokedBy: string | null;
  revokeReason: string | null;
}

export type WaiverStatusFilter = "active" | "all";
