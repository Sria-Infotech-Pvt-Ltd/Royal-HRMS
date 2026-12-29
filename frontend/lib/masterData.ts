// The master data that forms pick from (Company Codes, positions, leave types ...): for each kind, the page where it is
// maintained, who may add one, and which API call creates it. One table, so every "(+) Add" next to an empty list opens the
// same page, and one successful save there refreshes every form that is waiting for it.
//
// Fixed lists (employment types, work modes, separation reasons ...) are not here: nobody can add to them in the app.

import { API } from "@/lib/api/endpoints";
import { canOpenRoute, holdsRoutePermission, type RoutePermission } from "@/lib/routeAccess";

export type MasterKind =
  | "branch" | "orgUnit" | "position" | "branchAdminPosition" | "jobTemplate" | "employee"
  | "weeklyOffPattern" | "workingHours"
  | "salaryStructure" | "allowance" | "leaveType" | "gstRegistration"
  | "emailTemplate" | "appraisalTemplate" | "ratingScale" | "assessment" | "pageDesign" | "certificateDesign";

export interface MasterDefinition {
  /** English name of one record, translated where it is shown. */
  label: string;
  /** The page that maintains it, or null when the app has no page for it yet. */
  href: string | null;
  /** What the "Add" button on that page (and its API) needs. */
  createPermission: RoutePermission;
  /** The API paths that create one. ":id" stands for any single id. */
  createPaths: string[];
  /** How those paths are called; POST unless said otherwise. */
  createMethod?: "put";
  /** False when one save is only the first step (a salary structure still needs its components): the tab then stays open. */
  returnsAfterSave: boolean;
}

/** The query parameter that tells a maintenance page it was opened from a form that waits for a new record. */
export const MASTER_DATA_PARAM = "masterData";

const ORG_CHART = { href: "/dashboard/org-chart", createPermission: "org_structure.create", returnsAfterSave: true } as const;
const PERFORMANCE_SETTINGS = { href: "/dashboard/performance?tab=settings", createPermission: "performance.manage_cycles", returnsAfterSave: true } as const;
const PAGE_DESIGN = { createPermission: "settings.edit", createPaths: [API.settings.letterPageDesigns], returnsAfterSave: false } as const;

export const MASTER_DATA: Record<MasterKind, MasterDefinition> = {
  branch: {
    label: "Company Code", href: "/dashboard/branches", createPermission: { all: ["settings.edit", "branches.create"] },
    createPaths: [API.branches.list], returnsAfterSave: true,
  },
  orgUnit: { ...ORG_CHART, label: "Org unit", createPaths: [API.orgStructure.units.list] },
  position: { ...ORG_CHART, label: "Position", createPaths: [API.orgStructure.positions.list] },
  // Only a position given "Branch-wide access" can be a Company Code Admin's, so it is ready when its permissions are saved.
  branchAdminPosition: {
    ...ORG_CHART, label: "Position", createPermission: { all: ["org_structure.create", "settings.edit"] },
    createPaths: [API.orgStructure.positions.permissions(":id")], createMethod: "put",
  },
  jobTemplate: { ...ORG_CHART, label: "Job template", createPaths: [API.orgStructure.jobTemplates.list] },
  employee: {
    label: "Employee", href: "/dashboard/employees?action=hire", createPermission: "employees.create",
    // The hire wizard creates the employee on its last step; the quick form posts to the list.
    createPaths: [API.hireActions.complete(":id"), API.employees.list], returnsAfterSave: true,
  },
  weeklyOffPattern: {
    label: "Weekly Off Pattern", href: "/dashboard/settings/attendance-config", createPermission: "attendance.create",
    createPaths: [API.attendance.weeklyDayPolicies], returnsAfterSave: true,
  },
  workingHours: {
    label: "Shift", href: null, createPermission: "attendance.create",
    createPaths: [API.attendance.workingHoursPolicies], returnsAfterSave: true,
  },
  salaryStructure: {
    label: "Salary structure", href: "/dashboard/settings/payroll-config?tab=structures", createPermission: "payroll.create",
    createPaths: [API.payroll.structures], returnsAfterSave: false,
  },
  allowance: {
    label: "Allowance", href: "/dashboard/settings/payroll-config?tab=allowances", createPermission: "payroll.create",
    createPaths: [API.payroll.allowances], returnsAfterSave: true,
  },
  leaveType: {
    label: "Leave type", href: "/dashboard/settings/leave-policy", createPermission: ["settings.edit", "leave.approve"],
    createPaths: [API.leave.policy], returnsAfterSave: true,
  },
  gstRegistration: {
    label: "GST Registration", href: "/dashboard/settings/company", createPermission: "settings.edit",
    createPaths: [API.settings.gstRegistrations.list], returnsAfterSave: true,
  },
  emailTemplate: {
    label: "Email template", href: "/dashboard/settings/email-templates", createPermission: "settings.edit",
    createPaths: [API.settings.emailTemplates], returnsAfterSave: true,
  },
  appraisalTemplate: { ...PERFORMANCE_SETTINGS, label: "Appraisal template", createPaths: [API.performance.templates] },
  ratingScale: { ...PERFORMANCE_SETTINGS, label: "Rating scale", createPaths: [API.performance.ratingScales] },
  assessment: {
    label: "Assessment", href: "/dashboard/assessments", createPermission: "assessments.create",
    createPaths: [API.assessments.list], returnsAfterSave: false,
  },
  pageDesign: { ...PAGE_DESIGN, createPaths: [...PAGE_DESIGN.createPaths], label: "Page design", href: "/dashboard/settings/letters?tab=designs" },
  certificateDesign: { ...PAGE_DESIGN, createPaths: [...PAGE_DESIGN.createPaths], label: "Page design", href: "/dashboard/settings/certificates?tab=designs" },
};

export function isMasterKind(value: unknown): value is MasterKind {
  return typeof value === "string" && Object.hasOwn(MASTER_DATA, value);
}

const MASTER_KINDS = Object.keys(MASTER_DATA).filter(isMasterKind);

function matchesPath(template: string, path: string): boolean {
  const wanted = template.split("/");
  const actual = path.split("/");
  return wanted.length === actual.length && wanted.every((part, index) => part === ":id" || part === actual[index]);
}

/** The kinds of master data a successful call has just created (none for any other request). */
export function kindsCreatedBy(method: string, url: string): MasterKind[] {
  const path = url.split(/[?#]/)[0];
  return MASTER_KINDS.filter(kind => {
    const { createPaths, createMethod = "post" } = MASTER_DATA[kind];
    return createMethod === method.toLowerCase() && createPaths.some(template => matchesPath(template, path));
  });
}

export interface MasterAccess {
  permissions?: readonly string[];
  is_superuser?: boolean;
}

/** The maintenance page to open for a new record, or null when there is none or this person could not add one there. */
export function masterAddHref(kind: MasterKind, access: MasterAccess | null): string | null {
  const { href, createPermission } = MASTER_DATA[kind];
  if (!href || !access) return null;
  const isAllowed = access.is_superuser === true
    || (holdsRoutePermission(createPermission, access.permissions ?? []) && canOpenRoute(access, href));
  if (!isAllowed) return null;
  return `${href}${href.includes("?") ? "&" : "?"}${MASTER_DATA_PARAM}=${kind}`;
}
