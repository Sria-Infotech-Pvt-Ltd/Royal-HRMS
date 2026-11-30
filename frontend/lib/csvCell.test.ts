import { describe, expect, it } from "vitest";
import { csvCell } from "./exportEmployeesCsv";

describe("csvCell", () => {
  it("opens a value that would start a spreadsheet formula as text (CSV injection)", () => {
    expect(csvCell('=HYPERLINK("http://x","click")')).toBe(`"'=HYPERLINK(""http://x"",""click"")"`);
    for (const start of ["+91 98765", "-2+3", "@SUM(A1)", "\tx", "\rx"]) expect(csvCell(start).startsWith(`"'`)).toBe(true);
  });

  it("quotes ordinary values and doubles inner quotes", () => {
    expect(csvCell('Asha "AK" Rao')).toBe(`"Asha ""AK"" Rao"`);
    expect(csvCell(null)).toBe(`""`);
    expect(csvCell(42)).toBe(`"42"`);
  });
});
