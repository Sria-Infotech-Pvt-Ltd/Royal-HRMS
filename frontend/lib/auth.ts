// Client-side auth helpers — run in the browser only.

import { clearOneTimePasswords } from "@/lib/oneTimePasswords";

// Named royal_hrms_* until 2026-12-08, when they were renamed for AIRA HRMS (the server's token cookies too, see backend
// apps/accounts/services_session.py). The old names are no longer read; saveAuth and clearAuth delete them.
export const AUTH_COOKIE = "aira_hrms_auth";
export const USER_COOKIE = "aira_hrms_user";
const LEGACY_COOKIES = ["royal_hrms_auth", "royal_hrms_user", "royal_hrms_session_only"];

// Must match the backend refresh cookie (REFRESH_COOKIE_MAX_AGE, 7 days). These marker cookies are what proxy.ts checks to
// let a person into /dashboard; if they expired sooner than the refresh token, "Remember me" would sign people out early.
const COOKIE_MAX_AGE = 60 * 60 * 24 * 7; // 7 days

// The user cookie lists the person's permission codes. As a JSON array each code costs about 9 more characters once the cookie is
// URL-encoded (quotes and comma), which with 130+ codes pushed it past the 4096 bytes browsers accept, and the browser silently
// dropped it. Stored as one "~"-joined string instead (~ is neither URL-encoded nor part of any code).
const PERMISSION_SEPARATOR = "~";

export interface UserInfo {
  userId:              string;
  email:             string;
  name:              string;
  designation:       string;
  branch:            string;
  permissions:       string[];
  onboarding_status: string;   // 'pending' | 'submitted' | 'complete'
  requires_self_service_onboarding: boolean;
  assessment_status: string;   // 'pending' | 'complete'
  can_manage_team:   boolean;
  can_manage_branch: boolean;
  is_superuser:      boolean;
}

// Set while the person signed in with "Remember me" unticked: the marker cookies below are then session cookies too, like
// the httpOnly token cookies the server set, so closing the browser signs them out completely. Holds no data, only "1".
const SESSION_ONLY_COOKIE = "aira_hrms_session_only";

function clearLegacyCookies() {
  for (const name of LEGACY_COOKIES) document.cookie = `${name}=; path=/; max-age=0`;
}

function isSessionOnly(): boolean {
  return typeof document !== "undefined" && document.cookie.split("; ").some(row => row === `${SESSION_ONLY_COOKIE}=1`);
}

/**
 * Store the signed-in user's marker cookies. `persistent` is the "Remember me" choice at sign-in; later calls (status
 * updates) leave it out and keep whatever was chosen then.
 */
export function saveAuth(user: UserInfo, persistent?: boolean) {
  const keep = persistent ?? !isSessionOnly();
  const lifetime = keep ? `; max-age=${COOKIE_MAX_AGE}` : "";
  document.cookie = keep ? `${SESSION_ONLY_COOKIE}=; path=/; max-age=0` : `${SESSION_ONLY_COOKIE}=1; path=/; samesite=lax`;
  // Signal cookie — lets middleware know the user is authenticated
  document.cookie = `${AUTH_COOKIE}=1; path=/${lifetime}; samesite=lax`;
  // User info cookie — lets server components and middleware read name/designation/permissions
  document.cookie = `${USER_COOKIE}=${encodeUserCookie(user)}; path=/${lifetime}; samesite=lax`;
  clearLegacyCookies();
}

/** The value of the user cookie for this person (already URL-encoded). */
export function encodeUserCookie(user: UserInfo): string {
  return encodeURIComponent(JSON.stringify({ ...user, permissions: user.permissions.join(PERMISSION_SEPARATOR) }));
}

/** Read a user cookie value back (still URL-encoded). Accepts the older form too, where permissions were a JSON array. */
export function decodeUserCookie<T extends { permissions: string[] }>(raw: string): T {
  const parsed = JSON.parse(decodeURIComponent(raw)) as Omit<T, "permissions"> & { permissions?: string[] | string };
  const stored = parsed.permissions;
  const permissions = Array.isArray(stored) ? stored : (stored ?? "").split(PERMISSION_SEPARATOR).filter(Boolean);
  return { ...parsed, permissions } as T; // safe: permissions is normalised to string[] on the line above
}

/** Ends the sign-in in this browser: on sign-out and when the session has expired. */
export function clearAuth() {
  clearOneTimePasswords();
  document.cookie = `${AUTH_COOKIE}=; path=/; max-age=0`;
  document.cookie = `${USER_COOKIE}=; path=/; max-age=0`;
  document.cookie = `${SESSION_ONLY_COOKIE}=; path=/; max-age=0`;
  clearLegacyCookies();
}

export function setOnboardingStatus(newStatus: string) {
  const user = getStoredUser();
  if (user) saveAuth({ ...user, onboarding_status: newStatus });
}

export function setAssessmentStatus(newStatus: string) {
  const user = getStoredUser();
  if (user) saveAuth({ ...user, assessment_status: newStatus });
}

export function getStoredUser(): UserInfo | null {
  if (typeof window === "undefined") return null;
  try {
    const match = document.cookie
      .split("; ")
      .find((row) => row.startsWith(`${USER_COOKIE}=`));
    if (!match) return null;
    return decodeUserCookie<UserInfo>(match.split("=").slice(1).join("="));
  } catch {
    return null;
  }
}

// Branch scoping — the backend already enforces this server-side for hr_admin
// (it ignores/overrides any ?branch= param and returns only that user's branch).
// These helpers exist so the UI stays consistent with what the API actually
// returns, rather than showing an "All Branches" option that silently no-ops.
export function isUnrestrictedUser(user: UserInfo | null): boolean {
  // is_superuser alone misses real System Admin accounts — that Django flag
  // is only ever set by User.objects.create_superuser() (e.g. via
  // `manage.py createsuperuser`), while system_admin-role users created
  // afterward through the normal employee flow don't get it (and so carry
  // a branch, like any other employee).
  // settings.edit is the permission the backend itself
  // already treats as "full org-wide bypass" everywhere else (leave, expense,
  // attendance, dashboard, accounts, recruitment) — check it here too so this
  // matches what the API actually does instead of drifting from it.
  return user?.is_superuser === true || (user?.permissions?.includes("settings.edit") ?? false);
}

export function getEffectiveBranch(user: UserInfo | null): string {
  return isUnrestrictedUser(user) ? "" : (user?.branch ?? "");
}
