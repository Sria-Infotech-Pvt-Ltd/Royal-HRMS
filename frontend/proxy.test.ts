// Route guard: a signed-in user whose access token is missing or expired is
// never treated as approved — they go to /session-check (or /login), never
// straight to the dashboard. With a token, onboarding status decides.
import { describe, expect, it } from "vitest";
import { NextRequest } from "next/server";
import { proxy } from "./proxy";
import { safeNextPath, shouldStopRetrying } from "./app/session-check/_logic";

const b64url = (o: object) => Buffer.from(JSON.stringify(o)).toString("base64url");
function token(claims: Record<string, unknown>, expiresInS = 600): string {
  return `${b64url({ alg: "HS256" })}.${b64url({ exp: Math.floor(Date.now() / 1000) + expiresInS, ...claims })}.sig`;
}

function req(path: string, cookies: Record<string, string>): NextRequest {
  const cookie = Object.entries(cookies).map(([k, v]) => `${k}=${v}`).join("; ");
  return new NextRequest(new URL(path, "http://hrms.test"), { headers: { cookie } });
}
const where = (res: Response) => {
  const loc = res.headers.get("location");
  return loc ? new URL(loc).pathname + new URL(loc).search : null;   // null = allowed through
};

const signedIn = { royal_hrms_auth: "1", royal_refresh_token: "r" };
const candidate = (status: string, extra: Record<string, unknown> = {}) =>
  ({ ...signedIn, royal_access_token: token({ onboarding_status: status, assessment_status: "complete", must_change_password: false, permissions: [], ...extra }) });

describe("proxy: an unknown session is never treated as approved", () => {
  it("expired access cookie (gone) + refresh cookie -> /session-check, keeping the requested page", () => {
    expect(where(proxy(req("/dashboard", signedIn)))).toBe("/session-check?next=%2Fdashboard");
    expect(where(proxy(req("/onboarding", signedIn)))).toBe("/session-check?next=%2Fonboarding");
  });

  it("an expired token (still present) is treated the same", () => {
    const stale = { ...signedIn, royal_access_token: token({ onboarding_status: "submitted" }, -60) };
    expect(where(proxy(req("/onboarding", stale)))).toBe("/session-check?next=%2Fonboarding");
  });

  it("no refresh cookie either -> sign in again", () => {
    expect(where(proxy(req("/dashboard", { royal_hrms_auth: "1" })))).toBe("/login");
  });

  it("/session-check itself is reachable without a token", () => {
    expect(where(proxy(req("/session-check?next=/dashboard", signedIn)))).toBeNull();
  });
});

describe("proxy: onboarding status from a valid token", () => {
  it("submitted: a typed dashboard URL goes back to /onboarding", () => {
    expect(where(proxy(req("/dashboard", candidate("submitted"))))).toBe("/onboarding");
    expect(where(proxy(req("/dashboard/my-attendance", candidate("submitted"))))).toBe("/onboarding");
    expect(where(proxy(req("/onboarding", candidate("submitted"))))).toBeNull();
  });

  it("submitted: the assessments portal stays closed", () => {
    expect(where(proxy(req("/onboarding/assessments", candidate("submitted"))))).toBe("/onboarding");
  });

  it("a token without an onboarding claim is not approval", () => {
    const noClaim = { ...signedIn, royal_access_token: token({ permissions: [] }) };
    expect(where(proxy(req("/dashboard", noClaim)))).toBe("/onboarding");
  });

  it("complete: the dashboard opens and /onboarding moves on", () => {
    expect(where(proxy(req("/dashboard", candidate("complete"))))).toBeNull();
    expect(where(proxy(req("/onboarding", candidate("complete"))))).toBe("/dashboard");
  });

  it("complete with assessments pending: sent to the assessments portal", () => {
    expect(where(proxy(req("/dashboard", candidate("complete", { assessment_status: "pending" }))))).toBe("/onboarding/assessments");
  });

  it("superusers are exempt, as before", () => {
    expect(where(proxy(req("/dashboard", candidate("pending", { is_superuser: true }))))).toBeNull();
  });
});

describe("session-check helpers", () => {
  it("follows only same-site paths", () => {
    expect(safeNextPath("/onboarding")).toBe("/onboarding");
    expect(safeNextPath("/dashboard/leave?tab=2")).toBe("/dashboard/leave?tab=2");
    expect(safeNextPath("https://evil.example")).toBe("/dashboard");
    expect(safeNextPath("//evil.example")).toBe("/dashboard");
    expect(safeNextPath("/\\evil.example")).toBe("/dashboard");
    expect(safeNextPath("/session-check?next=/x")).toBe("/dashboard");
    expect(safeNextPath(null)).toBe("/dashboard");
  });

  it("stops instead of looping when a renewal just happened", () => {
    expect(shouldStopRetrying(0, 5_000)).toBe(false);
    expect(shouldStopRetrying(1_000, 5_000)).toBe(true);
    expect(shouldStopRetrying(1_000, 20_000)).toBe(false);
  });
});

describe("proxy: Approvals page", () => {
  const withPerms = (permissions: string[]) => candidate("complete", { permissions });
  it("opens for a WFH-only approver", () => {
    expect(where(proxy(req("/dashboard/approvals", withPerms(["wfh.approve"]))))).toBeNull();
  });
  it("still opens for leave and expense approvers", () => {
    expect(where(proxy(req("/dashboard/approvals", withPerms(["leave.approve"]))))).toBeNull();
    expect(where(proxy(req("/dashboard/approvals", withPerms(["expenses.approve"]))))).toBeNull();
  });
  it("stays closed without an approve permission", () => {
    expect(where(proxy(req("/dashboard/approvals", withPerms(["wfh.create"]))))).toBe("/dashboard");
  });
});
