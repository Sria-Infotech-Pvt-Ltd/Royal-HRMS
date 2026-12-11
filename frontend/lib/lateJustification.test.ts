import { describe, expect, it } from "vitest";
import { lateFormErrors, lateStatusBadge, lateSummary, proofError, reviewTrail } from "./lateJustification";
import { notificationRoute } from "@/components/NotificationBell";
import { correctionToMyItem } from "@/app/dashboard/my-requests/_data";
import { correctionToItem as correctionToApprovalItem } from "@/app/dashboard/approvals/_data";

const file = (name: string, size: number) => new File([new Uint8Array(size)], name);

describe("late justification form checks", () => {
  it("medical needs proof; other reasons don't", () => {
    expect(lateFormErrors("medical", "Fever, saw a doctor first.", null).document).toMatch(/Medical reasons need proof/);
    expect(lateFormErrors("transport", "Train was cancelled today.", null)).toEqual({});
    expect(lateFormErrors("medical", "Fever, saw a doctor first.", null, true)).toEqual({});   // resubmit keeps proof
  });

  it("explanation is optional, only capped", () => {
    expect(lateFormErrors("other", "", null)).toEqual({});
    expect(lateFormErrors("other", "late", null)).toEqual({});
    expect(lateFormErrors("other", "x".repeat(1001), null).explanation).toMatch(/under 1000/);
    expect(lateFormErrors("", "", null)).toEqual({});                       // reason optional too
    expect(lateFormErrors("bogus", "", null).reason).toMatch(/Choose a reason/);
    expect(lateFormErrors("medical", "", null).document).toMatch(/Medical reasons need proof/);   // chosen Medical keeps the proof rule
  });

  it("a system-closed request is never listed as rejected in My Requests or Team Approvals", () => {
    const base = { id: "abcdef12", date: "2026-12-10", kind: "late_justification" as const, status: "rejected" as const,
      reason: "", reason_label: "Not provided", created_at: "2026-12-10 07:26", reviewed_at: "2026-12-10 08:00",
      l1_approver_name: null, l1_status: null, l1_remarks: "", l2_approver_name: null, l2_status: null, l2_remarks: "",
      punch_type: "IN" as const, original_in: "07:25", original_out: null, requested_in: null, requested_out: null,
      name: "Late Emp", employee_id: "LJE", department: "", branch: "North", can_action: false };
    const closed = { ...base, closed_automatically: true, auto_raised: true };
    expect(correctionToMyItem(closed as never).displayStatus).toBe("cancelled");
    expect(correctionToMyItem(closed as never).title).toBe("Late Clock-in — Closed (no longer late)");
    expect(correctionToMyItem(base as never).displayStatus).toBe("rejected");
    const item = correctionToApprovalItem(closed as never);
    expect(item.displayStatus).toBe("cancelled");
    expect(item.detailPrimary).toBe("Late Clock-in — Closed (no longer late)");
    expect(correctionToApprovalItem(base as never).displayStatus).toBe("rejected");
  });

  it("a request closed by the system is not shown as Rejected", () => {
    expect(lateStatusBadge({ status: "rejected", closed_automatically: true }).label).toBe("Closed — no longer late");
    expect(lateStatusBadge({ status: "rejected", closed_automatically: false }).label).toBe("Rejected");
    expect(lateStatusBadge({ status: "pending", closed_automatically: false }).label).toBe("Pending");
  });

  it("late summary shows clock-in, delay, grace and shift", () => {
    expect(lateSummary(null)).toBe("");
    expect(lateSummary({ shift_start: "07:00", shift_end: "17:00", grace_minutes: 10, clock_in: "07:25",
      late_by_minutes: 25, beyond_grace_minutes: 15, late_by_label: "25 min", beyond_grace_label: "15 min" }))
      .toBe("07:25 · 25 min late (15 min beyond the 10-min grace) · shift 07:00–17:00");
  });

  it("approver late notifications open the request in Team Approvals", () => {
    expect(notificationRoute({ module: "regularization", reference_id: "abc-1" })).toBe("/dashboard/approvals?late=abc-1");
    expect(notificationRoute({ module: "attendance", reference_id: "abc-1" })).toBe("/dashboard/my-attendance");
    expect(notificationRoute({ module: "regularization", reference_id: "" })).toBe("/dashboard/my-attendance");
  });

  it("file type and size", () => {
    expect(proofError(file("a.txt", 10))).toMatch(/PDF, JPG or PNG/);
    expect(proofError(file("a.pdf", 5 * 1024 * 1024 + 1))).toMatch(/5 MB/);
    expect(proofError(file("a.PDF", 0))).toMatch(/empty/);
    expect(proofError(file("scan.jpeg", 100))).toBeNull();
  });

  it("review trail shows who decided and why", () => {
    expect(reviewTrail({ l1_status: "approved", l1_remarks: "", l1_approver_name: "Ravi",
      l2_status: "resubmit", l2_remarks: "Upload the note", l2_approver_name: null }))
      .toEqual(["Manager (Ravi) approved", "HR asked to resubmit: Upload the note"]);
  });
});
