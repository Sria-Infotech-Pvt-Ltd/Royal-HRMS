// Which permission each protected dashboard page needs. proxy.ts enforces it (sending anyone without it back to /dashboard);
// the dashboards read the same table so a tile or row links only to a page the person can actually open. Pure, so it can
// run in the proxy and in the browser and be tested without either. The backend APIs still check every request.

// A string: that permission. An array: any one of them. { all }: every one of them.
export type RoutePermission = string | string[] | { all: string[] };

export const ROUTE_PERMISSIONS: Record<string, RoutePermission> = {
  "/dashboard/announcements": "announcements.view",
  "/dashboard/interview-list": "recruitment.view",
  "/dashboard/hr": "employees.view",
  // Also hosts the Onboarding Approvals tab (?tab=onboarding) — an HR user
  // with onboarding.approve but not recruitment.view must still be able to
  // reach it; recruitment.view alone would otherwise gate out anyone whose
  // job is only reviewing onboarding submissions, not candidates.
  "/dashboard/candidate-review": ["recruitment.view", "onboarding.approve"],
  // /dashboard/assessments intentionally absent — every employee can view
  // their own assigned assessments here, not just assessments.* holders
  // (same self-service reasoning as /dashboard/separation below). The page
  // itself picks admin management vs. EmployeeMyAssessments based on
  // permission (see app/dashboard/assessments/page.tsx's isAdminView check).
  // Client-side redirects straight to /dashboard/candidate-review?tab=onboarding
  // — this route's own guard must accept the exact same permissions as that
  // real destination, or the redirect never gets a chance to fire.
  "/dashboard/onboarding-approvals": ["recruitment.view", "onboarding.approve"],
  "/dashboard/email-logs": "email_logs.view",
  "/dashboard/employees": "employees.view",
  "/dashboard/org-chart": "org_chart.view",
  // Reporting managers follow the requests they raised, HR approvers decide, HR Admin sees all of them and the settings. Which
  // requests each of them gets is decided by the server (apps/accounts/services_position_change_access.py).
  "/dashboard/position-changes": ["employees.view", "employees.approve", "settings.edit"],
  // Account administrators: both permissions, the same rule as Change Password and its APIs (views_password_management.py).
  "/dashboard/password-management": { all: ["employees.reset_password", "employees.edit"] },
  // The menu (and the branch list API) use branches.view; settings.view stays accepted so nobody loses access they had.
  "/dashboard/branches": ["branches.view", "settings.view"],
  // The menu entry and the picker API both need facial_recognition.approve; without a rule here anyone signed in could open the
  // page by typing its address and then be refused by every request it makes.
  "/dashboard/face-id-registrations": "facial_recognition.approve",
  "/dashboard/attendance": "attendance.view",
  "/dashboard/payroll": "payroll.view",
  "/dashboard/leave": "leave.view",
  "/dashboard/expenses": "expenses.view",
  "/dashboard/approvals": ["leave.approve", "expenses.approve", "payroll.edit", "employees.approve", "employees.raise_action", "facial_recognition.approve", "timesheet.approve", "payroll.committee_approve", "payroll.attendance_signoff", "payroll.query_respond"],
  // /dashboard/separation intentionally absent — every employee can create
  // and view their own separation request, not just Manager/HR (same
  // self-service reasoning as my-payslip/my-attendance above). The page
  // itself scopes what each viewer sees and can do
  // (see app/dashboard/separation/_access.ts).
  "/dashboard/documents": "documents.view",
  // Anyone who can run at least one report. Each report still needs its own permission on the server, so this only
  // decides who may open the screen; a person with none of them sees an empty list.
  "/dashboard/reports": ["reports.view", "employees.export", "attendance.view", "leave.approve", "wfh.approve", "separation.approve", "facial_recognition.approve", "recruitment.view", "timesheet.report"],
  // The Audit Log page lives at /dashboard/settings/audit and its API needs audit.view. This used to be keyed as
  // "/dashboard/audit" (a path that does not exist), so the page fell under "/dashboard/settings" and needed
  // settings.view as well — anyone holding audit.view alone was sent back to the dashboard. The longest matching
  // route wins, so this entry now decides.
  "/dashboard/settings/audit": "audit.view",
  // Appraisal approvers (final approval, increment decision, applying an approved increment) open their approval inbox here;
  // every appraisal API checks the same permissions and the employee's scope again.
  "/dashboard/performance": ["performance.manage_cycles", "performance.review_team", "employees.approve", "payroll.committee_approve", "payroll.edit"],
  "/dashboard/settings": "settings.view",
  "/dashboard/settings/leave-policy": "settings.view",
  "/dashboard/settings/leave-credit-rules": "settings.view",
  "/dashboard/settings/holiday-calendar": "settings.view",
};

/** The protected route that decides `pathname` (the longest matching entry), or undefined when the page is open to everyone signed in. */
export function protectedRouteFor(pathname: string): string | undefined {
  return Object.keys(ROUTE_PERMISSIONS)
    .filter(route => pathname === route || pathname.startsWith(route + "/"))
    .sort((a, b) => b.length - a.length)[0];
}

export function holdsRoutePermission(needed: RoutePermission, permissions: readonly string[]): boolean {
  if (typeof needed === "string") return permissions.includes(needed);
  if (Array.isArray(needed)) return needed.some(permission => permissions.includes(permission));
  return needed.all.every(permission => permissions.includes(permission));
}

export interface RouteAccessInput {
  permissions?: readonly string[];
  /** A payroll attendance sign-off is waiting on this person: the proxy then opens Approvals for them (signed token claim). */
  has_payroll_signoff?: boolean;
}

/** True when proxy.ts would let this person open `href` (its query string and #fragment are ignored). Display only. */
export function canOpenRoute(access: RouteAccessInput, href: string): boolean {
  const pathname = href.split(/[?#]/)[0];
  const route = protectedRouteFor(pathname);
  if (!route) return true;
  if (holdsRoutePermission(ROUTE_PERMISSIONS[route], access.permissions ?? [])) return true;
  return route === "/dashboard/approvals" && access.has_payroll_signoff === true;
}

/** Opens a page: a click handler for `href`, or undefined when the guard would refuse it (the item is then not a link). */
export type RouteOpener = (href: string) => (() => void) | undefined;
