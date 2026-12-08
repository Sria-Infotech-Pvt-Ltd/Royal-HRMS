import { describe, expect, it } from "vitest";
import { approvalsStillNeeded, canSubmitDecision, committeeState, formatChange, formatInr, percentChange } from "./payrollCommittee";

describe("committeeState", () => {
  it("is approved once the committee approved, even if an earlier calculation was sent back", () => {
    expect(committeeState({ is_approved: true, is_sent_back: false })).toBe("approved");
  });
  it("is sent back while a member's send-back stands", () => {
    expect(committeeState({ is_approved: false, is_sent_back: true })).toBe("sent_back");
  });
  it("is waiting otherwise", () => {
    expect(committeeState({ is_approved: false, is_sent_back: false })).toBe("waiting");
  });
});

describe("approvalsStillNeeded", () => {
  it("counts the approvals still missing, never below zero", () => {
    expect(approvalsStillNeeded({ required_approvals: 2, approved_count: 0 })).toBe(2);
    expect(approvalsStillNeeded({ required_approvals: 2, approved_count: 1 })).toBe(1);
    expect(approvalsStillNeeded({ required_approvals: 1, approved_count: 3 })).toBe(0);
  });
});

describe("percentChange and formatChange", () => {
  it("compares with the previous payroll to one decimal place, with the sign always shown", () => {
    expect(formatChange(percentChange("105000.00", "100000.00") as number)).toBe("+5%");
    expect(formatChange(percentChange("98500", "100000") as number)).toBe("-1.5%");
    expect(formatChange(percentChange("100000", "100000") as number)).toBe("0%");
  });
  it("has nothing to compare against when the previous payroll was zero or missing", () => {
    expect(percentChange("1000", "0")).toBeNull();
    expect(percentChange("1000", "not a number")).toBeNull();
  });
});

describe("formatInr", () => {
  it("uses the rupee symbol, Indian grouping and no paise", () => {
    expect(formatInr("1234567.89")).toBe("₹12,34,568");
    expect(formatInr(-150000)).toBe("-₹1,50,000");
    expect(formatInr("oops")).toBe("—");
  });
});

describe("canSubmitDecision", () => {
  it("needs a reason to send back, but not to approve", () => {
    expect(canSubmitDecision(true, "   ")).toBe(false);
    expect(canSubmitDecision(true, "LOP is wrong for Sales")).toBe(true);
    expect(canSubmitDecision(false, "")).toBe(true);
  });
});
