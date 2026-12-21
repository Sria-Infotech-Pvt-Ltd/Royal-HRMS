// Organization > Admin Changed Employee Passwords (backend apps/accounts/views_password_management.py). No password appears
// in any of these shapes: the server keeps none.

/** One employee whose password an administrator has changed, with the latest such change. */
export interface EmployeePasswordRow {
  employee: string;
  employee_code: string;
  employee_name: string;
  branch: string;
  department: string;
  /** Employment type (Permanent, Contract, Intern...); empty when none is set. */
  employee_type: string;
  /** False once the employee has left. */
  is_active: boolean;
  change_id: string;
  changed_at: string;
  changed_by_name: string;
  /** Whether the password set by that change still signs the employee in (they have not chosen another since). */
  is_assigned_password_current: boolean;
  /** Whether to offer Change Password on the row (the server re-checks when it is used). */
  can_change_password: boolean;
}

interface Page<T> {
  count: number;
  page: number;
  page_size: number;
  total_pages: number;
  results: T[];
}

/** What the list can be filtered by, the same whatever filters are in force. */
export interface EmployeePasswordChoices {
  branches: string[];
  departments: string[];
  employee_types: string[];
}

export interface EmployeePasswordPage extends Page<EmployeePasswordRow>, EmployeePasswordChoices {}

export interface PasswordHistoryRow {
  id: string;
  changed_by_name: string;
  changed_at: string;
  is_latest: boolean;
}

export type PasswordHistoryPage = Page<PasswordHistoryRow>;

export interface EmployeePasswordFilters {
  search: string;
  branch: string;
  department: string;
  /** One of the employment types, or UNASSIGNED_EMPLOYMENT_TYPE. */
  employee_type: string;
}
