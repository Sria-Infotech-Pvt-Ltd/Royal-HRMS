// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AxiosError, type AxiosResponse, type InternalAxiosRequestConfig } from "axios";

// Recurring-401 investigation (docs/auth-401.md): how the session ends, and that it ends exactly once.
const mocks = vi.hoisted(() => ({ post: vi.fn(), clearAuth: vi.fn() }));
vi.mock("./auth", () => ({ clearAuth: () => mocks.clearAuth() }));
vi.mock("axios", async importOriginal => {
  const actual = await importOriginal<typeof import("axios")>();
  actual.default.post = ((...args: unknown[]) => mocks.post(...args)) as typeof actual.default.post;
  return actual;
});

import clientApi, {
  isSessionKnownExpired, markIntentionalLogout, refreshAccessTokenQuietly, renewLoginIfStale, resetSessionExpired,
} from "./clientApi";

function reply(config: InternalAxiosRequestConfig, status: number): AxiosResponse {
  return { data: {}, status, statusText: String(status), headers: {}, config };
}
const rejection = (status: number) =>
  new AxiosError(`status ${status}`, "ERR_BAD_REQUEST", undefined, null, reply({} as InternalAxiosRequestConfig, status));

let expiredEvents = 0;
const onExpired = () => { expiredEvents += 1; };

beforeEach(() => {
  expiredEvents = 0;
  mocks.post.mockReset();
  mocks.clearAuth.mockReset();
  localStorage.clear();
  resetSessionExpired();
  clientApi.defaults.adapter = async config => { throw new AxiosError("no", "ERR_BAD_REQUEST", config, null, reply(config, 401)); };
  window.addEventListener("session:expired", onExpired);
});
afterEach(() => window.removeEventListener("session:expired", onExpired));

describe("signing in again after a sign-out", () => {
  it("re-enables the keep-alive: a login with nothing on record is renewed", async () => {
    markIntentionalLogout();
    resetSessionExpired();                      // what the login page calls after a successful sign-in
    mocks.post.mockResolvedValue({ status: 200, data: {} });
    await renewLoginIfStale();
    expect(mocks.post).toHaveBeenCalledTimes(1);
  });

  it("re-enables the session-expired event: a dead session shows the overlay instead of 401ing silently", async () => {
    markIntentionalLogout();
    resetSessionExpired();
    mocks.post.mockRejectedValue(rejection(401));
    await clientApi.get("/anything/").catch(() => undefined);
    expect(expiredEvents).toBe(1);
  });
});

describe("a refresh rejected for a background caller (keep-alive, notifications)", () => {
  it("ends the session at once, so every tab goes to /login and requests stop", async () => {
    mocks.post.mockRejectedValue(rejection(401));
    await refreshAccessTokenQuietly();
    expect(isSessionKnownExpired()).toBe(true);
    expect(mocks.clearAuth).toHaveBeenCalledTimes(1);
    expect(expiredEvents).toBe(1);
  });

  it("does it once, however many background callers hit the dead session", async () => {
    mocks.post.mockRejectedValue(rejection(401));
    await renewLoginIfStale();
    await renewLoginIfStale();
    await refreshAccessTokenQuietly();
    expect(expiredEvents).toBe(1);
    expect(mocks.post).toHaveBeenCalledTimes(1);
  });

  it.each([503, 500, 403])("a %i says nothing about the token and keeps the session", async status => {
    mocks.post.mockRejectedValue(rejection(status));
    await refreshAccessTokenQuietly();
    expect(isSessionKnownExpired()).toBe(false);
    expect(expiredEvents).toBe(0);
  });
});
