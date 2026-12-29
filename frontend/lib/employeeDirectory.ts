// Rules of the Employee Directory's chosen columns, added filters and sorting. The server checks all of it again.

import type { CSSProperties } from "react";
import { formatDateSlash } from "@/lib/formatDate";
import type {
  DirectoryCatalogue, DirectoryConfig, DirectoryField, DirectoryFilter, DirectoryFilterValue, DirectoryOperator, DirectorySort,
} from "@/types/employeeDirectory";

/** The columns before anyone chooses. The server's default_columns say the same; these are used until (or if never) it answers. */
export const STANDARD_COLUMNS: string[] = ["designation", "department", "employee_type", "branch", "status", "date_of_joining", "reporting_manager"];

const STANDARD_LABEL: Record<string, string> = {
  designation: "Position", department: "Department", employee_type: "Employment Type", branch: "Location", status: "Status",
  date_of_joining: "Joined", reporting_manager: "Reporting Manager",
};

export const OPERATOR_LABEL: Record<DirectoryOperator, string> = {
  contains: "contains", not_contains: "does not contain", equals: "equals", is_empty: "is empty", is_not_empty: "is not empty",
  is: "is", is_not: "is not", on: "on", before: "before", after: "after", between: "between",
  greater_than: "greater than", less_than: "less than",
};

export type FieldsByKey = ReadonlyMap<string, DirectoryField>;

export function fieldsByKey(catalogue: DirectoryCatalogue | null): FieldsByKey {
  return new Map((catalogue?.categories ?? []).flatMap(category => category.fields).map(field => [field.key, field]));
}

export function columnLabel(key: string, fields: FieldsByKey): string {
  return fields.get(key)?.label ?? STANDARD_LABEL[key] ?? key;
}

// ── Columns ──────────────────────────────────────────────────────────────────

/** The list with the item at `from` moved to `to`; unchanged when either is outside it. */
export function moved(columns: string[], from: number, to: number): string[] {
  if (from === to || from < 0 || to < 0 || from >= columns.length || to >= columns.length) return columns;
  const next = [...columns];
  next.splice(to, 0, ...next.splice(from, 1));
  return next;
}

/** `columns` with `keys` shown (added at the end) or hidden; the others keep their order. */
export function withColumns(columns: string[], keys: string[], isShown: boolean): string[] {
  return isShown ? [...columns, ...keys.filter(key => !columns.includes(key))] : columns.filter(key => !keys.includes(key));
}

const NAME_WIDTH = 1.9;
const COLUMN_WIDTH: Record<string, number> = {
  designation: 1.3, department: 1.25, employee_type: 0.9, branch: 0.9, status: 1.3, date_of_joining: 0.85, reporting_manager: 1.15,
};
const LONG_TEXT = /email|address|^all_|family|nominees|skills|certifications|documents/;
const PIXELS_PER_WIDTH = 98.6;   // one width unit when the table is at its narrowest
const GAP = 12;
const ROW_PADDING = 56;
const MENU_WIDTH = 46;

function columnWidth(key: string, fields: FieldsByKey): number {
  if (COLUMN_WIDTH[key] !== undefined) return COLUMN_WIDTH[key];
  if (LONG_TEXT.test(key)) return 2;
  return fields.get(key)?.kind === "date" ? 0.95 : 1.25;
}

/** Grid columns for the header and the rows. The table never gets narrower than its columns need: it scrolls sideways instead. */
export function tableStyle(columns: string[], fields: FieldsByKey): CSSProperties {
  const widths = [NAME_WIDTH, ...columns.map(key => columnWidth(key, fields))];
  const total = widths.reduce((sum, width) => sum + width, 0);
  const narrowest = Math.round(ROW_PADDING + MENU_WIDTH + GAP * widths.length + PIXELS_PER_WIDTH * total);
  // CSSProperties has no custom properties; both are plain strings read by directory-theme.css.
  return { "--emp-cols": `${widths.map(width => `${width}fr`).join(" ")} ${MENU_WIDTH}px`, "--emp-min": `${narrowest}px` } as CSSProperties;
}

/** A click on a heading: ascending, descending, then back to the usual order (by employee ID). */
export function nextSort(sort: DirectorySort | null, field: string): DirectorySort | null {
  if (sort?.field !== field) return { field, direction: "asc" };
  return sort.direction === "asc" ? { field, direction: "desc" } : null;
}

// ── Filters ──────────────────────────────────────────────────────────────────

export function needsValue(op: DirectoryOperator): boolean {
  return op !== "is_empty" && op !== "is_not_empty";
}

/** An untouched value for an operator: nothing, a list of dropdown values, a pair, or one text. */
export function blankValue(op: DirectoryOperator): DirectoryFilterValue {
  if (!needsValue(op)) return null;
  if (op === "between") return ["", ""];
  return op === "is" || op === "is_not" ? [] : "";
}

/** The filter with another operator, keeping what was typed when the new operator takes the same kind of value. */
export function withOperator(filter: DirectoryFilter, op: DirectoryOperator): DirectoryFilter {
  const blank = blankValue(op);
  const isPair = (operator: DirectoryOperator) => operator === "between";
  const isSameShape = needsValue(filter.op) === needsValue(op) && isPair(filter.op) === isPair(op) && Array.isArray(filter.value) === Array.isArray(blank);
  return { ...filter, op, value: isSameShape ? filter.value : blank };
}

export function filterProblem(filter: DirectoryFilter): "missing" | "reversed" | null {
  if (!needsValue(filter.op)) return null;
  if (!Array.isArray(filter.value)) return filter.value?.trim() ? null : "missing";
  if (filter.op !== "between") return filter.value.length > 0 ? null : "missing";
  const [from = "", to = ""] = filter.value;
  if (!from.trim() || !to.trim()) return "missing";
  const isReversed = Number.isNaN(Number(from)) || Number.isNaN(Number(to)) ? from > to : Number(from) > Number(to);
  return isReversed ? "reversed" : null;
}

const MAX_NAMED_CHOICES = 3;

/** What a chip says after the field and operator: `"example.com"`, "Permanent, Contract", "01-04-2024 – 31-03-2025". */
export function filterValueText(filter: DirectoryFilter, field: DirectoryField | undefined, translate: (text: string) => string): string {
  if (filter.value === null || !needsValue(filter.op)) return "";
  const show = (value: string) => (field?.kind === "date" ? formatDateSlash(value) || value : value);
  if (!Array.isArray(filter.value)) return field?.kind === "text" ? `"${filter.value}"` : show(filter.value);
  if (filter.op === "between") return filter.value.map(show).join(" – ");
  const names = filter.value.map(value => translate(field?.options.find(option => option.value === value)?.label ?? value));
  return names.length > MAX_NAMED_CHOICES ? `${names.slice(0, MAX_NAMED_CHOICES).join(", ")} +${names.length - MAX_NAMED_CHOICES}` : names.join(", ");
}

// ── Saved views ──────────────────────────────────────────────────────────────

/** Whether the table shows exactly this view. The search is not part of a view, and toolbar filters have no order. */
export function isSameConfig(first: DirectoryConfig, second: DirectoryConfig): boolean {
  const comparable = ({ columns, filters, sort, toolbar }: DirectoryConfig) => JSON.stringify([
    columns, filters.map(({ field, op, value }) => [field, op, value]), sort && [sort.field, sort.direction],
    Object.entries(toolbar).filter(([key, value]) => key !== "search" && value).sort(([a], [b]) => a.localeCompare(b)),
  ]);
  return comparable(first) === comparable(second);
}
