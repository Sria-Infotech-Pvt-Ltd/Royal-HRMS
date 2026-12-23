// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { API } from "@/lib/api/endpoints";
import type { RequirementWaiver } from "@/types/attendanceRequirements";

const WAIVER: RequirementWaiver = {
  id: "w1", employeeCode: "E001", fullName: "Asha Rao", key: "profile_photo", label: "Profile photo", reason: "No camera", waivedBy: "HR One",
  createdAt: "2026-12-20T10:00:00Z", expiresOn: "2027-01-19", revokedAt: null, revokedBy: null, revokeReason: null,
};
const urls: string[] = [];
vi.mock("@/hooks/useFetch", () => ({
  useFetch: (url: string) => { urls.push(url); return { data: { count: 1, next: null, previous: null, results: [WAIVER] }, loading: false, error: null, status: null, refetch: vi.fn() }; },
}));

import WaiversTab from "./WaiversTab";

afterEach(cleanup);

describe("WaiversTab", () => {
  it("lists waivers read-only, active ones first, and can switch to all", () => {
    render(<WaiversTab />);
    expect(screen.getByText("Asha Rao")).toBeTruthy();
    expect(screen.getByText("No camera")).toBeTruthy();
    expect(screen.getByText("HR One")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Undo|Waive/ })).toBeNull();
    expect(urls[0]).toBe(API.attendance.requirements.waiverList(1, "active"));
    fireEvent.click(screen.getByRole("button", { name: "All" }));
    expect(urls[urls.length - 1]).toBe(API.attendance.requirements.waiverList(1, "all"));
  });
});
