// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import CookieNotice from "./CookieNotice";

beforeEach(() => window.localStorage.clear());
afterEach(cleanup);

describe("CookieNotice", () => {
  it("shows the notice with a link to the cookie policy until Got it is pressed", () => {
    render(<CookieNotice />);
    expect(screen.getByRole("region", { name: "Cookie notice" }).textContent)
      .toContain("We use cookies to ensure you get the best experience. Check our cookie policy.");
    expect(screen.getByRole("link", { name: "cookie policy" }).getAttribute("href")).toBe("/cookie-policy");
    fireEvent.click(screen.getByRole("button", { name: "Got it" }));
    expect(screen.queryByRole("region", { name: "Cookie notice" })).toBeNull();
  });

  it("stays hidden once dismissed in this browser", () => {
    window.localStorage.setItem("aira_cookie_notice_seen", "1");
    render(<CookieNotice />);
    expect(screen.queryByRole("region", { name: "Cookie notice" })).toBeNull();
  });
});
