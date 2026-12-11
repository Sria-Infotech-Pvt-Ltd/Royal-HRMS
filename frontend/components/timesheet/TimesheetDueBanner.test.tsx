import { describe, expect, it } from "vitest";
import { pendingWeeks } from "./TimesheetDueBanner";

const current = (status: "draft" | "submitted" | "returned" | "approved" | null) =>
  ({ week_start: "2026-12-07", week_end: "2026-12-13", timesheet_status: status, submitted: false });
const previous = (status: "draft" | "submitted" | "returned" | "approved") =>
  ({ week_start: "2026-11-30", week_end: "2026-12-06", status, is_late: false });

describe("pendingWeeks", () => {
  it("lists nothing once both weeks are handed in", () => {
    expect(pendingWeeks(current("submitted"), previous("approved"), "2026-12-11")).toEqual([]);
  });

  it("lists this week until it is submitted, due until Friday and overdue after", () => {
    expect(pendingWeeks(current(null), null, "2026-12-11")[0]).toMatchObject({ week: "2026-12-07", isOverdue: false });
    expect(pendingWeeks(current("draft"), null, "2026-12-12")[0]).toMatchObject({ isOverdue: true });
  });

  it("lists last week as overdue when it was never submitted, first", () => {
    const items = pendingWeeks(current("submitted"), previous("draft"), "2026-12-08");
    expect(items).toEqual([{ week: "2026-11-30", end: "2026-12-06", isOverdue: true, isReturned: false }]);
  });

  it("marks a sent-back sheet", () => {
    expect(pendingWeeks(current("returned"), null, "2026-12-09")[0].isReturned).toBe(true);
  });
});
