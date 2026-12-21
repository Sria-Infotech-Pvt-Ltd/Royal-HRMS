// @vitest-environment jsdom
// The newly assigned password is readable only by the administrator who set it, only for that change, with no
// time limit, and is gone after sign-out or leaving the page. Nothing is written to a cookie or to browser storage.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { clearAuth } from "./auth";
import { clearOneTimePasswords, onOneTimePasswordsChange, readOneTimePassword, rememberOneTimePassword } from "./oneTimePasswords";

const PASSWORD = "Assigned#Pass2026";
const remember = (changeId = "change-1", password = PASSWORD) =>
  rememberOneTimePassword("emp-1", { password, changeId, assignedBy: "admin-1" });
const read = (changeId: string | null = "change-1", viewer: string | undefined = "admin-1") => readOneTimePassword("emp-1", changeId, viewer);

beforeEach(() => { vi.useFakeTimers(); });
afterEach(() => { clearOneTimePasswords(); vi.useRealTimers(); });

describe("one-time passwords", () => {
  it("gives the password back only for the same change and the same administrator", () => {
    remember();
    expect(read()?.password).toBe(PASSWORD);
    expect(read("change-2")).toBeNull();
    expect(read(null)).toBeNull();
    expect(readOneTimePassword("emp-1", "change-1", "admin-2")).toBeNull();
    expect(readOneTimePassword("emp-1", "change-1", undefined)).toBeNull();
    expect(readOneTimePassword("emp-2", "change-1", "admin-1")).toBeNull();
  });

  it("keeps only the newest password of an employee", () => {
    remember();
    remember("change-2", "Second#Pass2026");
    expect(read()).toBeNull();
    expect(read("change-2")?.password).toBe("Second#Pass2026");
  });

  it("does not expire while the administrator stays signed in on the page", () => {
    remember();
    vi.advanceTimersByTime(12 * 60 * 60_000);
    expect(read()?.password).toBe(PASSWORD);
  });

  it("tells the screen when a password is assigned and when it is cleared", () => {
    const listener = vi.fn();
    const stop = onOneTimePasswordsChange(listener);
    remember();
    clearOneTimePasswords();
    expect(listener).toHaveBeenCalledTimes(2);
    stop();
    remember();
    expect(listener).toHaveBeenCalledTimes(2);
  });

  it("is cleared on sign-out and when the page is left", () => {
    remember();
    clearAuth();
    expect(read()).toBeNull();
    remember();
    window.dispatchEvent(new Event("pagehide"));
    expect(read()).toBeNull();
  });

  it("is never written to a cookie or to browser storage", () => {
    remember();
    expect(document.cookie + JSON.stringify(localStorage) + JSON.stringify(sessionStorage)).not.toContain(PASSWORD);
  });
});
