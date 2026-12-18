import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/clientApi", () => ({ default: { get: vi.fn(), post: vi.fn() } }));

import { assignedMessage } from "./ShiftAssignmentTab";

describe("Shift assignment recalculation message", () => {
  it("plain assignment", () => {
    expect(assignedMessage("the employee")).toBe("Shift assigned to the employee.");
  });
  it("reports recalculated days and the days left unchanged by finalised payroll", () => {
    expect(assignedMessage("E", { updated: 12, locked: 0 })).toBe("Shift assigned to E. Attendance recalculated for 12 day(s).");
    expect(assignedMessage("E", { updated: 3, locked: 2 }))
      .toBe("Shift assigned to E. Attendance recalculated for 3 day(s); 2 day(s) in finalised payroll left unchanged.");
  });
});
