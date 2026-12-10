import { describe, expect, it } from "vitest";
import { formatPayAmount, formatRupees } from "./formatMoney";

describe("formatRupees", () => {
  it("groups digits the Indian way", () => {
    expect(formatRupees("150000")).toBe("Rs 1,50,000");
    expect(formatRupees(12345678)).toBe("Rs 1,23,45,678");
  });

  it("puts the minus sign before Rs for a negative amount", () => {
    expect(formatRupees("-150000.00")).toBe("-Rs 1,50,000");
  });

  it("shows zero plainly and a dash for a non-number", () => {
    expect(formatRupees(0)).toBe("Rs 0");
    expect(formatRupees("abc")).toBe("—");
  });
});

describe("formatPayAmount", () => {
  it("always shows two decimals, so whole and part-rupee amounts read alike", () => {
    expect(formatPayAmount("15000")).toBe("₹15,000.00");
    expect(formatPayAmount("832.5")).toBe("₹832.50");
    expect(formatPayAmount(14167.5)).toBe("₹14,167.50");
  });

  it("groups digits the Indian way and puts the minus sign first", () => {
    expect(formatPayAmount(1234567.891)).toBe("₹12,34,567.89");
    expect(formatPayAmount("-500")).toBe("-₹500.00");
  });

  it("shows a dash for a non-number", () => {
    expect(formatPayAmount("abc")).toBe("—");
  });
});
