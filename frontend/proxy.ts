import { NextRequest, NextResponse } from "next/server";
import { ROUTE_PERMISSIONS, holdsRoutePermission, protectedRouteFor } from "@/lib/routeAccess";

// Same names as lib/auth.ts (AUTH_COOKIE) and backend apps/accounts/services_session.py (ACCESS_COOKIE).
const AUTH_COOKIE = "aira_hrms_auth";
const ACCESS_COOKIE = "aira_access_token";
const REFRESH_COOKIE = "aira_refresh_token";

// The permission each protected page needs, and the longest-match rule, live in lib/routeAccess.ts so the dashboards can
// link only to pages this guard will open.

function decodeJwtPayload(token: string): Record<string, unknown> {
  try {
    const segment = token.split(".")[1];
    if (!segment) return {};
    const base64 = segment.replace(/-/g, "+").replace(/_/g, "/");
    return JSON.parse(atob(base64)) as Record<string, unknown>;
  } catch {
    return {};
  }
}

function getPermissions(request: NextRequest): string[] {
  const token = request.cookies.get(ACCESS_COOKIE)?.value;
  if (!token) return [];
  const payload = decodeJwtPayload(token);
  return Array.isArray(payload.permissions) ? (payload.permissions as string[]) : [];
}

// Onboarding/assessment/must-change-password/superuser gates used to read
// aira_hrms_user — a plain, non-httpOnly cookie the client sets via
// document.cookie (see lib/auth.ts saveAuth/setOnboardingStatus/
// setAssessmentStatus) and can therefore edit freely in devtools to force
// any value here. The real API still rejects anything that value would
// have let through, so this was never an actual data-exposure path — but
// it did mean a user could bypass these route gates and briefly see
// dashboard/change-password shell/layout they shouldn't. These now come
// from the signed aira_access_token JWT instead
// (apps.accounts.tokens.RoleBasedRefreshToken / FreshClaimsTokenRefreshSerializer
// keep the volatile ones re-derived from the current User row on every
// login/refresh), matching how getPermissions() above already worked.
function getJwtPayload(request: NextRequest): Record<string, unknown> {
  const token = request.cookies.get(ACCESS_COOKIE)?.value;
  if (!token) return {};
  return decodeJwtPayload(token);
}

function getMustChangePassword(request: NextRequest): boolean {
  return getJwtPayload(request).must_change_password === true;
}

function getOnboardingStatus(request: NextRequest): string {
  const payload = getJwtPayload(request);
  return typeof payload.onboarding_status === "string" ? payload.onboarding_status : "complete";
}

function requiresSelfServiceOnboarding(request: NextRequest): boolean {
  return getJwtPayload(request).requires_self_service_onboarding === true;
}

function getAssessmentStatus(request: NextRequest): string {
  const payload = getJwtPayload(request);
  return typeof payload.assessment_status === "string" ? payload.assessment_status : "complete";
}

function getCanManageTeam(request: NextRequest): boolean {
  return getJwtPayload(request).can_manage_team === true;
}

function getCanManageBranch(request: NextRequest): boolean {
  return getJwtPayload(request).can_manage_branch === true;
}

function getIsSuperuser(request: NextRequest): boolean {
  return getJwtPayload(request).is_superuser === true;
}

export function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;

  // API routes — passed straight to the Django backend by the rewrite in next.config.ts, which forwards the browser's cookies.
  // Django authenticates from the aira_access_token cookie itself (CookieJWTAuthentication). This used to also copy the token
  // into an Authorization header, which sent the ~4 KB token twice: together with the other cookies that pushed the request
  // past Node's 16 KB header limit, so some calls (including /token/refresh/) were rejected with 400/431 and the session
  // could not renew itself, which showed up as a wall of 401s.
  if (pathname.startsWith("/api/")) {
    return NextResponse.next();
  }

  const isAuthenticated = request.cookies.get(AUTH_COOKIE)?.value === "1";
  const isLoginPage = pathname.startsWith("/login");
  const isOnboarding = pathname.startsWith("/onboarding");
  const isChangePasswordPage = pathname.startsWith("/change-password");
  // Account activation (the new-hire invite link) is deliberately reached
  // signed out — there's no session yet at that point, only a one-time
  // token in the URL the page itself validates against the backend.
  const isActivatePage = pathname.startsWith("/activate");
  // The candidate's one-time onboarding link is opened signed out too; the page exchanges it for a limited session.
  const isOnboardingStartPage = pathname.startsWith("/onboarding/start/");
  // Admin-triggered password reset is reached signed out too — the
  // employee's existing session was invalidated when HR reset it, and
  // this page validates its own one-time token against the backend.
  const isAdminResetPage = pathname.startsWith("/reset-password/");
  // The cookie policy is linked from the cookie notice on the sign-in page, so it must open signed out.
  const isCookiePolicyPage = pathname === "/cookie-policy";
  // The privacy policy is linked from the sign-in page ("By signing in, you agree to ..."), so it must open signed out too.
  const isPrivacyPage = pathname === "/privacy";

  if (!isAuthenticated && !isLoginPage && !isActivatePage && !isOnboardingStartPage && !isAdminResetPage && !isCookiePolicyPage && !isPrivacyPage) {
    return NextResponse.redirect(new URL("/login", request.url));
  }

  // Signed in, the cookie policy opens inside the app (sidebar, top bar, footer) like the privacy page; signed out it stays standalone.
  if (isAuthenticated && isCookiePolicyPage) {
    return NextResponse.redirect(new URL("/dashboard/cookie-policy", request.url));
  }

  if (isAuthenticated && isLoginPage) {
    const token = request.cookies.get(ACCESS_COOKIE)?.value;
    const isTokenValid = (() => {
      if (!token) return false;
      try {
        const payload = decodeJwtPayload(token);
        const exp = payload.exp as number | undefined;
        return exp ? exp * 1000 > Date.now() : true;
      } catch { return false; }
    })();
    if (isTokenValid) {
      const dest = getMustChangePassword(request) ? "/change-password" : "/dashboard";
      return NextResponse.redirect(new URL(dest, request.url));
    }
  }

  // A temporary or admin-reset password must be replaced before anything
  // else is reachable — checked ahead of onboarding/assessment/permission
  // gates below since fixing the account's credentials comes first.
  if (isAuthenticated && !isLoginPage) {
    const mustChangePassword = getMustChangePassword(request);
    if (mustChangePassword && !isChangePasswordPage) {
      return NextResponse.redirect(new URL("/change-password", request.url));
    }
    if (!mustChangePassword && isChangePasswordPage) {
      return NextResponse.redirect(new URL("/dashboard", request.url));
    }
  }

  if (isAuthenticated && !isChangePasswordPage) {
    const onboardingStatus = getOnboardingStatus(request);
    const requiresOnboarding = requiresSelfServiceOnboarding(request);
    const assessmentStatus = getAssessmentStatus(request);
    const canManageTeam    = getCanManageTeam(request);
    const canManageBranch  = getCanManageBranch(request);
    const isSuperuser      = getIsSuperuser(request);
    const isAssessmentsPage = pathname.startsWith("/onboarding/assessments");

    // "approved" means HR has approved the onboarding form; only then can
    // the employee access the assessment portal.
    // Superusers are platform/IT-provisioned admin accounts, never hired
    // through the candidate pipeline — the onboarding wizard never applies
    // to them, regardless of their onboarding_status value (see login/page.tsx
    // for the matching exemption at login time). Branch Admin is the same
    // kind of administrative account (assigned at branch-creation time, not
    // hired through the candidate pipeline), so it gets the same exemption.
    const needsOnboarding = requiresOnboarding && onboardingStatus !== "complete" && !isSuperuser && !canManageBranch;
    // Default assessments get auto-assigned to every new employee record on
    // creation — including managers — with no role distinction, so a manager
    // can end up with assessment_status "pending" despite the pre-onboarding
    // assessment portal being meant for new-hire employees, not managers.
    // Exempt can_manage_team here since the backend doesn't. Superusers and
    // Branch Admin are exempt too, for the same reason as needsOnboarding above.
    const needsAssessments = onboardingStatus === "complete" && assessmentStatus === "pending" && !canManageTeam && !canManageBranch && !isSuperuser;

    // Block /onboarding/assessments until HR has approved the onboarding form.
    // Without this explicit check the route slips through because isOnboarding
    // is true for any /onboarding/* path, masking the needsOnboarding guard below.
    if (isAssessmentsPage && needsOnboarding) {
      return NextResponse.redirect(new URL("/onboarding", request.url));
    }

    // Onboarding-incomplete users must stay on /onboarding
    if (needsOnboarding && !isOnboarding) {
      return NextResponse.redirect(new URL("/onboarding", request.url));
    }

    // Employees with a pending assessment must go to /onboarding/assessments
    if (needsAssessments && !isAssessmentsPage) {
      return NextResponse.redirect(new URL("/onboarding/assessments", request.url));
    }

    // Fully onboarded or approved users must not linger on /onboarding base page
    if (!needsOnboarding && isOnboarding && !needsAssessments && !isAssessmentsPage) {
      return NextResponse.redirect(new URL("/dashboard", request.url));
    }
  }

  // Permission check for protected dashboard routes
  if (isAuthenticated && pathname.startsWith("/dashboard")) {
    const matchedRoute = protectedRouteFor(pathname);

    // The access token lasts 15 minutes and the browser then deletes its cookie, while the refresh token (7 days) is still
    // there. With no access token there is nothing to read the permissions from, and refusing here sent every full reload and
    // every back/forward navigation to a guarded page (org chart, employees, leave ...) to /dashboard before the app could renew
    // the token. Let the page load: the app renews the token on its first request, the backend checks permissions on every API
    // call, and the next navigation is checked against the fresh token as usual.
    const isAwaitingTokenRenewal = !request.cookies.get(ACCESS_COOKIE)?.value && Boolean(request.cookies.get(REFRESH_COOKIE)?.value);

    if (matchedRoute && !isAwaitingTokenRenewal) {
      // A superuser's token carries no permission list (the full list made the cookie too big for browsers to keep); the
      // is_superuser claim stands for all of them.
      const hasPermission = getIsSuperuser(request) || holdsRoutePermission(ROUTE_PERMISSIONS[matchedRoute], getPermissions(request));
      // A payroll attendance sign-off waiting on this person (backend apps/payroll/signoff.py, re-read on every token refresh):
      // they are emailed to approve it on Approvals > Attendance Approval, so that page must open for them.
      const hasPayrollSignoff = matchedRoute === "/dashboard/approvals" && getJwtPayload(request).has_payroll_signoff === true;
      if (!hasPermission && !hasPayrollSignoff) {
        return NextResponse.redirect(new URL("/dashboard", request.url));
      }
    }
  }

  return NextResponse.next();
}

export const config = {
  // "models/" is excluded so face-api.js can load its weight files (JSON
  // manifests + extensionless shard binaries) under /public/models/ even
  // when the current user still needs onboarding — otherwise this proxy's
  // onboarding-gate redirect (below) intercepts those static asset requests
  // and 307s them to /onboarding, and face-api.js silently fails trying to
  // parse the returned HTML as model weights.
  matcher: ["/((?!_next/static|_next/image|favicon\\.ico|models/|.*\\.(?:png|jpg|jpeg|svg|gif|webp|ico|woff2?|ttf|otf|mp4|pdf|json)$).*)"],
};
