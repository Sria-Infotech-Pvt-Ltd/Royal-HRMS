
// @vitest-environment jsdom
// Interview List: Interview Done / Selected need an interview that has taken place (IST).
// A blocked change opens a popup (Cancel / Edit Interview Details) and never reaches the server.
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const api = vi.hoisted(() => ({ get: vi.fn(), patch: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/clientApi", () => ({ default: api }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast: vi.fn() }) }));
vi.mock("@/hooks/usePermission", () => ({ usePermission: () => true }));
vi.mock("@/hooks/useCurrentUser", () => ({ useCurrentUser: () => ({ id: "u1" }) }));
vi.mock("@/lib/auth", () => ({ isUnrestrictedUser: () => true, getEffectiveBranch: () => "" }));
vi.mock("@/components/Modal", () => ({
  default: ({ title, children, footer }: { title?: React.ReactNode; children: React.ReactNode; footer?: React.ReactNode }) =>
    <div data-testid="modal">{title}{children}{footer}</div>,
}));
vi.mock("./EditCandidateModal", () => ({
  EditCandidateModal: ({ candidate }: { candidate: { name: string } }) => <div data-testid="edit-modal">{candidate.name}</div>,
}));
vi.mock("./MarkCandidateModal", () => ({
  MarkCandidateModal: () => <div data-testid="mark-modal" />,
}));

import { API } from "@/lib/api/endpoints";
import InterviewListPage from "./page";
import { interviewNotYetHeld, interviewSchedulePassed, istNow, type Candidate } from "./_data";

const DAY = 86_400_000;
const istDate = (offsetDays: number) => istNow(new Date(Date.now() + offsetDays * DAY)).date;

function candidate(over: Partial<Candidate>): Candidate {
  return {
    id: 7, name: "Test Candidate", email: "candidate@example.test", phone: "", position_applied: "Engineer",
    branch: null, branch_name: "", interview_date: null, interview_time: null, interviewer: null,
    interviewer_name: "", interview_mode: "in_person", meeting_link: "", notes: "",
    status: "interview_scheduled", referral_by: null, referral_by_name: "", details_filled: false,
    hr_approved: false, portal_credentials_sent: false, portal_user: null, assessment_status: null,
    added_by_name: "", created_at: "", updated_at: "", ...over,
  };
}

const CHOICES = [
  { value: "pending", label: "Pending" }, { value: "screening", label: "Screening" },
  { value: "interview_scheduled", label: "Interview Scheduled" }, { value: "interview_done", label: "Interview Done" },
  { value: "selected", label: "Selected" }, { value: "rejected", label: "Rejected" },
];

let el: HTMLDivElement, root: Root;

async function mount(c: Candidate) {
  api.get.mockImplementation((url: string) => Promise.resolve({
    data: {
      data: url === API.recruitment.candidates
        ? { results: [c], count: 1, page: 1, page_size: 20, total_pages: 1, status_choices: CHOICES }
        : { results: [] },
    },
  }));
  el = document.createElement("div");
  document.body.appendChild(el);
  root = createRoot(el);
  await act(async () => { root.render(<InterviewListPage />); });
  await act(async () => {});
}

const statusSelect = () => Array.from(el.querySelectorAll("tbody select"))[0] as HTMLSelectElement;
const button = (text: string) => Array.from(el.querySelectorAll("button")).find(b => b.textContent?.includes(text));
const popupShown = () => el.textContent?.includes("Interview not yet completed") ?? false;

async function choose(value: string) {
  const sel = statusSelect();
  const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value")!.set!;
  await act(async () => { setter.call(sel, value); sel.dispatchEvent(new Event("change", { bubbles: true })); });
}

beforeEach(() => { api.get.mockReset(); api.patch.mockReset(); api.post.mockReset(); });
afterEach(() => { act(() => root.unmount()); el.remove(); });

describe("Interview List — interview not yet held", () => {
  it("a future interview blocks Interview Done; Cancel keeps the status and sends nothing", async () => {
    await mount(candidate({ interview_date: istDate(2), interview_time: "10:30:00" }));
    await choose("interview_done");
    expect(popupShown()).toBe(true);
    expect(el.textContent).toContain("10:30 (IST)");
    expect(api.patch).not.toHaveBeenCalled();
    expect(statusSelect().value).toBe("interview_scheduled");

    await act(async () => { button("Cancel")!.click(); });
    expect(popupShown()).toBe(false);
    expect(api.patch).not.toHaveBeenCalled();
    expect(api.post).not.toHaveBeenCalled();
    expect(statusSelect().value).toBe("interview_scheduled");
    expect(el.querySelector('[data-testid="edit-modal"]')).toBeNull();
  });

  it("Edit Interview Details opens the existing edit modal for that candidate", async () => {
    await mount(candidate({ interview_date: istDate(2) }));
    await choose("interview_done");
    await act(async () => { button("Edit Interview Details")!.click(); });
    expect(el.querySelector('[data-testid="edit-modal"]')?.textContent).toBe("Test Candidate");
    expect(api.patch).not.toHaveBeenCalled();
  });

  it("no interview date blocks Selected before the email modal opens", async () => {
    await mount(candidate({ status: "screening" }));
    await choose("selected");
    expect(popupShown()).toBe(true);
    expect(el.textContent).toContain("No interview date is recorded");
    expect(el.querySelector('[data-testid="mark-modal"]')).toBeNull();
    expect(api.patch).not.toHaveBeenCalled();
  });

  it("a past interview can be marked Interview Done", async () => {
    await mount(candidate({ interview_date: istDate(-1), interview_time: "10:00:00" }));
    api.patch.mockResolvedValue({ data: { data: candidate({ interview_date: istDate(-1), status: "interview_done" }) } });
    await choose("interview_done");
    expect(popupShown()).toBe(false);
    expect(api.patch).toHaveBeenCalledWith(API.recruitment.candidateStatus(7), { status: "interview_done" });
  });

  it("Rejected is not blocked by a future interview", async () => {
    await mount(candidate({ interview_date: istDate(3) }));
    await choose("rejected");
    expect(popupShown()).toBe(false);
    expect(el.querySelector('[data-testid="mark-modal"]')).not.toBeNull();
  });

  it("a server refusal opens the same popup with the server's schedule", async () => {
    await mount(candidate({ interview_date: istDate(-1) }));
    api.patch.mockRejectedValue({ response: { data: { message: "x", data: {
      code: "interview_not_yet_held", interview_date: istDate(4), interview_time: "16:00",
    } } } });
    await choose("interview_done");
    expect(popupShown()).toBe(true);
    expect(el.textContent).toContain("16:00 (IST)");
    expect(statusSelect().value).toBe("interview_scheduled");
  });
});

describe("interview timing helpers (IST)", () => {
  const NOON_IST = new Date("2026-03-10T06:30:00Z"); // 2026-03-10 12:00 IST

  it("compares against IST, not UTC", () => {
    expect(istNow(NOON_IST)).toEqual({ date: "2026-03-10", time: "12:00:00" });
    expect(istNow(new Date("2026-03-10T20:00:00Z")).date).toBe("2026-03-11");
  });

  it("interviewNotYetHeld", () => {
    expect(interviewNotYetHeld(null, null, NOON_IST)).toBe(true);
    expect(interviewNotYetHeld("2026-03-11", null, NOON_IST)).toBe(true);
    expect(interviewNotYetHeld("2026-03-10", "12:30:00", NOON_IST)).toBe(true);
    expect(interviewNotYetHeld("2026-03-10", "12:00", NOON_IST)).toBe(false);
    expect(interviewNotYetHeld("2026-03-10", "11:00:00", NOON_IST)).toBe(false);
    expect(interviewNotYetHeld("2026-03-10", null, NOON_IST)).toBe(false);
    expect(interviewNotYetHeld("2026-03-09", "23:00:00", NOON_IST)).toBe(false);
  });

  it("interviewSchedulePassed", () => {
    expect(interviewSchedulePassed(null, null, NOON_IST)).toBe(false);
    expect(interviewSchedulePassed("2026-03-09", null, NOON_IST)).toBe(true);
    expect(interviewSchedulePassed("2026-03-10", "11:00", NOON_IST)).toBe(true);
    expect(interviewSchedulePassed("2026-03-10", null, NOON_IST)).toBe(false);
    expect(interviewSchedulePassed("2026-03-10", "12:30:00", NOON_IST)).toBe(false);
    expect(interviewSchedulePassed("2026-03-11", null, NOON_IST)).toBe(false);
  });
});
