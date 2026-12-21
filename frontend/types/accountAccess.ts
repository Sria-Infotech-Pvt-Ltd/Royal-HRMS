/** Sign-in access of an employee, separate from employment status: "disabled" when an administrator switched sign-in off,
 *  or when the person has left (no access either way). */
export type AccountAccess = "enabled" | "disabled";

/** The directory's Account Status filter: everyone, or one access state. */
export type AccountAccessFilter = "all" | AccountAccess;

/** The disable record on GET /employees/<code>/ (only for people who may manage accounts). */
export interface AccountAccessDetails {
  login_disabled: boolean;
  login_disabled_reason: string;
  login_disabled_at: string | null;
  login_disabled_by_name: string | null;
  temporary_password_pending: boolean;
}

/** POST /employees/<uuid>/account/disable|enable/ */
export interface AccountAccessChangeResult extends AccountAccessDetails {
  id: string;
  account_access: AccountAccess;
}

/** Employees > Actions > Change Password: the employee shown read-only (GET /employees/<id>/change-password/). */
export interface AdminChangePasswordDetails {
  employee: {
    id: string;
    full_name: string;
    employee_id: string | null;
    email: string;
    account_access: AccountAccess;
  };
}

/** After the change: whether the "your password was changed" e-mail went out (it never carries the password). */
export interface AdminChangePasswordResult {
  email_sent: boolean;
  account_access: AccountAccess;
  /** The history row of this change, as listed on Organization > Admin Changed Employee Passwords. */
  change_id: string;
}

/** What the Change Password dialog tells its caller after a success. */
export interface AdminChangePasswordOutcome {
  message: string;
  emailSent: boolean;
}
