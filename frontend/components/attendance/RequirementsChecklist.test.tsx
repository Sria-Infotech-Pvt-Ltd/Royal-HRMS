// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { MyRequirement, MyRequirements } from "@/types/attendanceRequirements";

let answer: MyRequirements | null;
vi.mock("@/hooks/useFetch", () => ({
  useFetch: () => ({ data: answer, loading: false, error: null, status: null, refetch: vi.fn() }),
}));

vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast: vi.fn() }) }));

import RequirementsChecklist from "./RequirementsChecklist";

afterEach(cleanup);
beforeEach(() => { answer = null; });

const PHOTO: MyRequirement = {
  key: "profile_photo", label: "Profile photo", fixUrl: "/dashboard/ess?tab=profile", mode: "block", isMet: false, isWaived: false,
  isBlocking: true, deadline: null, blockFrom: "2026-12-30",
};
const FACE: MyRequirement = { ...PHOTO, key: "face_id", label: "Face ID", mode: "warn", isBlocking: false, deadline: "2027-01-05", blockFrom: null };

describe("RequirementsChecklist", () => {
  it("block mode: says attendance is paused, with the date, and links each item to its screen", () => {
    answer = { items: [PHOTO], isBlocked: true, hasWarning: false };
    render(<RequirementsChecklist />);
    expect(screen.getByText("Things to finish before you can mark attendance (1)")).toBeTruthy();
    expect(screen.getByText("Clock-in is paused from 30-12-2026")).toBeTruthy();
    expect(screen.getByText(/ask your manager or HR to add your time through an attendance correction/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Finish this" }).getAttribute("href")).toBe("/dashboard/ess?tab=profile");
  });

  it("warn mode: a reminder with the finish-by date", () => {
    answer = { items: [FACE], isBlocked: false, hasWarning: true };
    render(<RequirementsChecklist />);
    expect(screen.getByText("Please finish these (1)")).toBeTruthy();
    expect(screen.getByText("Finish by 05-01-2027")).toBeTruthy();
  });

  it("shows finished items as done next to the ones still to do", () => {
    answer = { items: [PHOTO, { ...FACE, isMet: true }], isBlocked: true, hasWarning: false };
    render(<RequirementsChecklist />);
    expect(screen.getByText("Done")).toBeTruthy();
    expect(screen.getAllByRole("link")).toHaveLength(1);
  });

  it("renders nothing when everything is met, or there is nothing to check", () => {
    answer = { items: [{ ...PHOTO, isMet: true, isBlocking: false }], isBlocked: false, hasWarning: false };
    const first = render(<RequirementsChecklist />);
    expect(first.container.innerHTML).toBe("");
    cleanup();
    answer = { items: [], isBlocked: false, hasWarning: false };
    expect(render(<RequirementsChecklist />).container.innerHTML).toBe("");
  });

  it("a requirement HR created shows its statement and an I confirm button instead of a link", () => {
    const confirmable: MyRequirement = { ...FACE, key: "custom_1", label: "Safety briefing", isConfirmable: true, statement: "I have read the site safety briefing." };
    answer = { items: [confirmable], isBlocked: false, hasWarning: true };
    render(<RequirementsChecklist />);
    expect(screen.getByText("I have read the site safety briefing.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "I confirm" })).toBeTruthy();
    expect(screen.queryByRole("link")).toBeNull();
  });
});
