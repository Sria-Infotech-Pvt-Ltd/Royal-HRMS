// Pure helpers for the salary structure editor: evaluation order (earnings first, then deductions, each by sequence),
// renumbering after a move, and which abbreviations a row's formula may use (only those calculated before it). The server
// applies the same rules when the structure is checked or submitted; this keeps the screen in step while editing.

import type { StructureRow } from "@/types/payrollSetup";

export type RowGroup = "earning" | "deduction";

export function groupOf(type: string | undefined): RowGroup {
  return type === "deduction" || type === "statutory" ? "deduction" : "earning";
}

/** Rows in evaluation order: earnings (by sequence) then deductions (by sequence). Stable for equal sequences. */
export function orderRows(rows: StructureRow[], typeOf: (abbreviation: string) => string | undefined): StructureRow[] {
  return rows
    .map((row, index) => ({ row, index }))
    .sort((left, right) => {
      const groupDiff = Number(groupOf(typeOf(left.row.abbreviation)) === "deduction") - Number(groupOf(typeOf(right.row.abbreviation)) === "deduction");
      return groupDiff || left.row.sequence - right.row.sequence || left.index - right.index;
    })
    .map(({ row }) => row);
}

/** Renumbers sequences 1..n inside each group, keeping the given order. */
export function renumber(rows: StructureRow[], typeOf: (abbreviation: string) => string | undefined): StructureRow[] {
  const counters: Record<RowGroup, number> = { earning: 0, deduction: 0 };
  return rows.map(row => {
    const group = groupOf(typeOf(row.abbreviation));
    counters[group] += 1;
    return { ...row, sequence: counters[group] };
  });
}

/** Moves the row at `index` one step up or down within its own group (crossing into the other group is not allowed). */
export function moveRow(rows: StructureRow[], index: number, step: -1 | 1, typeOf: (abbreviation: string) => string | undefined): StructureRow[] {
  const target = index + step;
  if (target < 0 || target >= rows.length) return rows;
  if (groupOf(typeOf(rows[index].abbreviation)) !== groupOf(typeOf(rows[target].abbreviation))) return rows;
  const next = [...rows];
  [next[index], next[target]] = [next[target], next[index]];
  return renumber(next, typeOf);
}

/** Abbreviations calculated before the row at `index` (what its formula and condition may use). */
export function knownBefore(rows: StructureRow[], index: number): string[] {
  return rows.slice(0, index).map(row => row.abbreviation).filter(Boolean);
}
