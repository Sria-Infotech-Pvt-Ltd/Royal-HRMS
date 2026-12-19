// @vitest-environment jsdom
// The phone-code window: the code is always shown, and HR is told plainly whether the email also went out.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { SmartGeoEnrollment } from "@/types/smartGeo";
import EnrollmentCodeModal from "./EnrollmentCodeModal";

afterEach(cleanup);

function show(emailStatus?: SmartGeoEnrollment["emailStatus"]) {
  const enrollment: SmartGeoEnrollment = { enrollmentCode: "AB12-CD34", enrollmentExpiresAt: "2026-12-19T12:00:00Z", emailStatus };
  render(<EnrollmentCodeModal employeeName="Asha Rao" enrollment={enrollment} onClose={vi.fn()} />);
}

describe("EnrollmentCodeModal", () => {
  it("says the code was also emailed when the email went out", () => {
    show("sent");
    expect(screen.getByText("AB12-CD34")).toBeTruthy();
    expect(screen.getByText("The code was also emailed to Asha Rao.")).toBeTruthy();
  });

  it("still shows the code, and tells HR to hand it over, when the email failed", () => {
    show("failed");
    expect(screen.getByText("AB12-CD34")).toBeTruthy();
    expect(screen.getByText("The email could not be sent. Give the code to Asha Rao yourself.")).toBeTruthy();
  });

  it("tells HR when the employee has no email address", () => {
    show("no_email");
    expect(screen.getByText("Asha Rao has no email address. Give the code to Asha Rao yourself.")).toBeTruthy();
  });

  it("shows no email line when no email was requested", () => {
    show(undefined);
    expect(screen.queryByRole("status")).toBeNull();
  });
});
