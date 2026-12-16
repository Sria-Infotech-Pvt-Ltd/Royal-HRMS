// Employee Data Excel export — request building and field-selection helpers
// for the Employees page (app/dashboard/employees). The backend
// (POST /api/employees/export/) re-checks every rule here; this only keeps
// the UI honest and the request well-formed.

export type ExportScope = "selected" | "filtered" | "all";

export interface ExportFieldOption {
  key:       string;
  label:     string;
  default:   boolean;
  sensitive: boolean;
  masked:    boolean;
  allowed:   boolean;
  /** "employees" (main sheet) or "experience" (Previous Experience sheet). */
  sheet?:    "employees" | "experience";
}

export interface ExportFieldGroup {
  key:    string;
  label:  string;
  fields: ExportFieldOption[];
}

export interface ExportCatalogue {
  groups:             ExportFieldGroup[];
  max_rows:           number;
  can_view_sensitive: boolean;
}

export interface EmployeeListFilters {
  search: string;
  branch: string;   // "all" = no filter
  dept:   string;   // "all" = no filter
  status: string;   // "all" = no filter
}

export interface ExportRequestBody {
  scope:         ExportScope;
  fields:        string[];
  employee_ids?: string[];
  filters?:      Record<string, string>;
}

/** Same rule as the backend's has_perm: superuser, the permission itself, or
 *  settings.edit (which grants every permission). */
export function hasPermissionLike(
  user: { is_superuser?: boolean; permissions?: string[] } | null | undefined,
  codename: string,
): boolean {
  if (!user) return false;
  if (user.is_superuser) return true;
  const perms = user.permissions ?? [];
  return perms.includes(codename) || perms.includes("settings.edit");
}

export function canExportEmployees(
  user: { is_superuser?: boolean; permissions?: string[] } | null | undefined,
): boolean {
  return hasPermissionLike(user, "employees.view") && hasPermissionLike(user, "employees.export");
}

/** The list filters the page is showing, in the export API's shape. */
export function exportFilters(f: EmployeeListFilters): Record<string, string> {
  const out: Record<string, string> = {};
  if (f.search.trim())  out.search     = f.search.trim();
  if (f.branch !== "all" && f.branch) out.branch     = f.branch;
  if (f.dept   !== "all" && f.dept)   out.department = f.dept;
  if (f.status !== "all" && f.status) out.status     = f.status;
  return out;
}

export function hasActiveFilters(f: EmployeeListFilters): boolean {
  return Object.keys(exportFilters(f)).length > 0;
}

export function defaultFieldKeys(groups: ExportFieldGroup[]): string[] {
  return groups.flatMap(g => g.fields.filter(f => f.default && f.allowed).map(f => f.key));
}

export function allowedFieldKeys(groups: ExportFieldGroup[]): string[] {
  return groups.flatMap(g => g.fields.filter(f => f.allowed).map(f => f.key));
}

/** Toggle every allowed field in one group on or off. */
export function setGroupFields(
  selected: string[], group: ExportFieldGroup, on: boolean,
): string[] {
  const keys = group.fields.filter(f => f.allowed).map(f => f.key);
  if (on) return Array.from(new Set([...selected, ...keys]));
  return selected.filter(k => !keys.includes(k));
}

/** Returns a user-facing problem, or null when the request can be sent. */
export function exportRequestProblem(
  scope: ExportScope, fields: string[], selectedCount: number,
): string | null {
  if (fields.length === 0) return "Select at least one field to export.";
  if (scope === "selected" && selectedCount === 0) return "Select at least one employee to export.";
  return null;
}

export function buildExportRequest(
  scope: ExportScope,
  fields: string[],
  selectedIds: string[],
  filters: EmployeeListFilters,
  groups: ExportFieldGroup[],
): ExportRequestBody {
  // Catalogue order, only fields the catalogue offers.
  const order = groups.flatMap(g => g.fields.map(f => f.key));
  const ordered = order.filter(k => fields.includes(k));
  const body: ExportRequestBody = { scope, fields: ordered };
  if (scope === "selected") body.employee_ids = [...selectedIds];
  if (scope === "filtered") body.filters = exportFilters(filters);
  return body;
}

export function employeeExportFilename(now: Date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `employees_export_${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}`
    + `_${pad(now.getHours())}${pad(now.getMinutes())}.xlsx`;
}
