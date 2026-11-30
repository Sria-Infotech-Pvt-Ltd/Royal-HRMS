import { describe, expect, it } from "vitest";
import type { StructureRow } from "@/types/payrollSetup";
import { knownBefore, moveRow, orderRows, renumber } from "./payrollSetup";

const TYPES: Record<string, string> = { BASIC: "earning", HRA: "earning", PF: "deduction", PT: "statutory" };
const typeOf = (abbreviation: string) => TYPES[abbreviation];
const row = (abbreviation: string, sequence: number): StructureRow => ({ abbreviation, sequence, formula: "", condition: "", amount: null });

describe("structure row order", () => {
  it("puts earnings first and deductions last, each by sequence", () => {
    const ordered = orderRows([row("PF", 1), row("HRA", 2), row("PT", 2), row("BASIC", 1)], typeOf);
    expect(ordered.map(item => item.abbreviation)).toEqual(["BASIC", "HRA", "PF", "PT"]);
  });

  it("a row may only use the abbreviations calculated before it", () => {
    const ordered = orderRows([row("BASIC", 1), row("HRA", 2), row("PF", 1)], typeOf);
    expect(knownBefore(ordered, 0)).toEqual([]);
    expect(knownBefore(ordered, 2)).toEqual(["BASIC", "HRA"]);
  });

  it("moves inside a group, renumbers, and never crosses from earnings into deductions", () => {
    const ordered = renumber(orderRows([row("BASIC", 1), row("HRA", 2), row("PF", 1)], typeOf), typeOf);
    const moved = moveRow(ordered, 1, -1, typeOf);
    expect(moved.map(item => `${item.abbreviation}${item.sequence}`)).toEqual(["HRA1", "BASIC2", "PF1"]);
    expect(moveRow(ordered, 1, 1, typeOf)).toBe(ordered);   // HRA cannot move below PF
    expect(moveRow(ordered, 0, -1, typeOf)).toBe(ordered);
  });
});
