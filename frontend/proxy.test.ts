import { describe, expect, it } from "vitest";
import { NextRequest } from "next/server";
import { proxy } from "./proxy";

// proxy.ts only decodes the token's payload (the backend checks the signature on every API call), so a fake signature is enough.
function accessToken(permissions: string[], extra: Record<string, unknown> = {}): string {
  const payload = Buffer.from(JSON.stringify({ permissions, ...extra })).toString("base64url");
  return `header.${payload}.signature`;
}

function request(path: string, cookies: Record<string, string>): NextRequest {
  const header = Object.entries(cookies).map(([name, value]) => `${name}=${value}`).join("; ");
  return new NextRequest(`http://localhost:3000${path}`, { headers: { cookie: header } });
}

function redirectTarget(response: Response): string | null {
  const location = response.headers.get("location");
  return location ? new URL(location).pathname : null;
}

describe("proxy: guarded dashboard pages", () => {
  const signedIn = { aira_hrms_auth: "1" };

  it("lets a person with the permission in", () => {
    const response = proxy(request("/dashboard/org-chart", { ...signedIn, aira_access_token: accessToken(["org_chart.view"]) }));
    expect(redirectTarget(response)).toBeNull();
  });

  it("lets a superuser in by the is_superuser claim even though the token carries no permission list", () => {
    // The full list made the token cookie bigger than browsers keep, so a superuser's token has none (backend apps/accounts/tokens.py).
    for (const path of ["/dashboard/org-chart", "/dashboard/settings/smtp", "/dashboard/employees"]) {
      const response = proxy(request(path, { ...signedIn, aira_access_token: accessToken([], { is_superuser: true }) }));
      expect(redirectTarget(response), path).toBeNull();
    }
  });

  it("sends a person without the permission to the dashboard", () => {
    const response = proxy(request("/dashboard/org-chart", { ...signedIn, aira_access_token: accessToken(["leave.view"]) }));
    expect(redirectTarget(response)).toBe("/dashboard");
  });

  it("does not bounce a reload to the dashboard once the access token has expired but the refresh token is still there", () => {
    // The browser deletes the 15-minute access cookie; the refresh cookie (7 days) remains. The app renews the token on its first request.
    for (const path of ["/dashboard/org-chart", "/dashboard/employees", "/dashboard/leave", "/dashboard/settings/smtp"]) {
      const response = proxy(request(path, { ...signedIn, aira_refresh_token: "refresh" }));
      expect(redirectTarget(response), path).toBeNull();
    }
  });

  it("still refuses when there is neither an access token nor a refresh token", () => {
    const response = proxy(request("/dashboard/org-chart", signedIn));
    expect(redirectTarget(response)).toBe("/dashboard");
  });

  it("still sends a signed-out visitor to the login page", () => {
    expect(redirectTarget(proxy(request("/dashboard/org-chart", {})))).toBe("/login");
  });
});
