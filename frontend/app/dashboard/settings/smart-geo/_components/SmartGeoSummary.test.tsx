// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { SmartGeoSummary as Summary } from "@/types/smartGeo";
import SmartGeoSummary from "./SmartGeoSummary";

afterEach(cleanup);

const SUMMARY: Summary = {
  branchId: 1, people: 39, switchedOn: 10, switchedOff: 29,
  phone: { registered: 4, suspended: 1, codeWaiting: 3, noPhone: 2 },
  codeEmail: { emailed: 3, failed: 1, noAddress: 1, notEmailed: 0 },
};

describe("SmartGeoSummary", () => {
  it("shows how many are switched on, registered and still need a phone", () => {
    render(<SmartGeoSummary summary={SUMMARY} isLoading={false} scopeLabel="Kondapur" />);
    expect(screen.getByText(/Kondapur/)).toBeTruthy();
    expect(screen.getByRole("img", { name: "Registered: 40%" })).toBeTruthy();
    expect(screen.getByText("Emailed").nextSibling?.textContent).toBe("3");
    expect(screen.getByText("Email failed").nextSibling?.textContent).toBe("1");
    expect(screen.getByText("No email address on file").nextSibling?.textContent).toBe("1");
  });

  it("says it cannot show who opened the email", () => {
    render(<SmartGeoSummary summary={SUMMARY} isLoading={false} scopeLabel="All branches" />);
    expect(screen.getByText(/cannot show whether the person opened it/)).toBeTruthy();
  });

  it("shows 0% when nobody is switched on, not a division error", () => {
    render(<SmartGeoSummary summary={{ ...SUMMARY, switchedOn: 0, phone: { registered: 0, suspended: 0, codeWaiting: 0, noPhone: 0 } }} isLoading={false} scopeLabel="All branches" />);
    expect(screen.getByRole("img", { name: "Registered: 0%" })).toBeTruthy();
  });

  it("shows a loading note while the counts arrive", () => {
    render(<SmartGeoSummary summary={undefined} isLoading scopeLabel="All branches" />);
    expect(screen.getByText("Loading…")).toBeTruthy();
  });
});
