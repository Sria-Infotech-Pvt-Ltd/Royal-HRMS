// The passwords this administrator has assigned with Change Password, so Organization > Admin Changed Employee Passwords can
// show or copy them. Held in this browser tab's memory only: never sent back by the server, never in a cookie or browser
// storage. There is no time limit (the user's decision, 16 Dec 2026); they are gone on sign-out or an expired session (lib/auth
// clearAuth), and when the page is refreshed, closed or left. Each one is tied to the
// change that set it and to the administrator who made it, so a later change, or another person signing in on the same browser,
// never sees it.

export interface OneTimePassword {
  password: string;
  /** The password change that set it (change_id of the Change Password response). */
  changeId: string;
  /** The administrator who assigned it: the only one it is shown to. */
  assignedBy: string;
}

const passwords = new Map<string, OneTimePassword>();   // by employee UUID: only the newest one of each
const listeners = new Set<() => void>();

function notify() {
  listeners.forEach(listener => listener());
}

export function rememberOneTimePassword(employeeUuid: string, entry: OneTimePassword) {
  passwords.set(employeeUuid, entry);
  // Leaving or refreshing the page: also covers the browser's back/forward cache, which would bring this memory back.
  window.addEventListener("pagehide", clearOneTimePasswords);
  notify();
}

/** The password set by exactly this change, for the administrator who made it, or null once it may no longer be shown. */
export function readOneTimePassword(employeeUuid: string, changeId: string | null, viewerId: string | undefined): OneTimePassword | null {
  const entry = passwords.get(employeeUuid);
  return entry && entry.changeId === changeId && entry.assignedBy === viewerId ? entry : null;
}

export function clearOneTimePasswords() {
  if (passwords.size === 0) return;
  passwords.clear();
  notify();
}

export function onOneTimePasswordsChange(listener: () => void): () => void {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}
