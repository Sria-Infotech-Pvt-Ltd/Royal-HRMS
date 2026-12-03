// Which home screen a signed-in person lands on, kept apart from which modules they can open.
//
// A superuser keeps the Workforce dashboard at /dashboard. A team manager (seat flag can_manage_team) lands on the
// Manager dashboard (/dashboard/team). Everyone else, HR included, lands on the employee-style workspace
// (/dashboard/ess). HR also has a dedicated HR dashboard (/dashboard/hr), reached from the top bar. Extra permissions add
// modules to the top bar (see navConfig.workspaceNav) and are still enforced by every route guard and API; choosing a
// home screen neither grants nor removes access.

export type DashboardKey = "hr" | "manager" | "employee";

export interface DashboardSession {
  is_superuser?: boolean;
  can_manage_team?: boolean;
  permissions?: string[];
}

export function resolveDashboard(session: DashboardSession): DashboardKey {
  if (session.is_superuser) return "hr";
  return session.can_manage_team ? "manager" : "employee";
}

/** True when the person may open the dedicated HR dashboard: a superuser, or someone holding employees.view who is NOT a
    team manager. The app's own manager bundle (the "L1 Approver" template, the Team manager toggle's defaults) includes
    employees.view so a manager can open their reports' records; that must not make them HR. A team manager's scope is
    their direct reports (core/access.py rule 3), while the HR dashboard counts a whole branch. Display only. */
export function hasHrDashboardAccess(session: DashboardSession): boolean {
  if (session.is_superuser) return true;
  return !session.can_manage_team && (session.permissions ?? []).includes("employees.view");
}

/** True when the person may open the team dashboard (/dashboard/team). */
export function canOpenTeamDashboard(session: DashboardSession): boolean {
  return !!session.can_manage_team;
}

/** True when the person may open another employee's workspace (superusers always may). */
export function canViewEmployeeWorkspace(session: DashboardSession): boolean {
  return !!session.is_superuser || (session.permissions ?? []).includes("employees.view_workspace");
}
