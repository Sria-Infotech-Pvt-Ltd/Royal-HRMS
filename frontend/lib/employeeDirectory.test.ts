import { describe, expect, it } from "vitest";
import type { DirectoryConfig, DirectoryField, DirectoryFilter } from "@/types/employeeDirectory";
import {
  blankValue, columnLabel, fieldsByKey, filterProblem, filterValueText, isSameConfig, moved, nextSort, STANDARD_COLUMNS, tableStyle, withColumns, withOperator,
} from "./employeeDirectory";
import { NO_TOOLBAR_FILTERS, toolbarFilters, toolbarParams } from "./employeeDirectoryToolbar";
import { columnsToExport } from "./employeeExportSelection";

const field = (key: string, over: Partial<DirectoryField> = {}): DirectoryField =>
  ({ key, label: key, kind: "text", operators: ["contains"], options: [], is_sortable: true, is_sensitive: false, is_masked: false, ...over });
const same = (text: string) => text;
const filter = (op: DirectoryFilter["op"], value: DirectoryFilter["value"], key = "work_email"): DirectoryFilter => ({ field: key, op, value });

describe("columns", () => {
  it("shows, hides and moves without disturbing the others", () => {
    expect(withColumns(["a", "b"], ["b", "c"], true)).toEqual(["a", "b", "c"]);
    expect(withColumns(["a", "b", "c"], ["b"], false)).toEqual(["a", "c"]);
    expect(moved(["a", "b", "c"], 0, 2)).toEqual(["b", "c", "a"]);
    expect(moved(["a", "b"], 0, -1)).toEqual(["a", "b"]);
  });

  it("keeps the standard table exactly as wide as it was, and grows with more columns", () => {
    const standard = tableStyle(STANDARD_COLUMNS, new Map()) as Record<string, string>;
    expect(standard["--emp-min"]).toBe("1140px");
    expect(standard["--emp-cols"]).toBe("1.9fr 1.3fr 1.25fr 0.9fr 0.9fr 1.3fr 0.85fr 1.15fr 46px");
    const wide = tableStyle([...STANDARD_COLUMNS, "work_email"], new Map()) as Record<string, string>;
    expect(parseInt(wide["--emp-min"], 10)).toBeGreaterThan(1300);
  });

  it("names the standard columns even before the field list has arrived", () => {
    expect(columnLabel("branch", new Map())).toBe("Location");
    const fields = fieldsByKey({ categories: [{ key: "contact", label: "Contact", fields: [field("work_email", { label: "Official Email" })] }], default_columns: [], pinned: [], max_columns: 60 });
    expect(columnLabel("work_email", fields)).toBe("Official Email");
  });

  it("sorts up, then down, then back to the usual order", () => {
    const up = nextSort(null, "branch");
    expect(up).toEqual({ field: "branch", direction: "asc" });
    const down = nextSort(up, "branch");
    expect(down).toEqual({ field: "branch", direction: "desc" });
    expect(nextSort(down, "branch")).toBeNull();
    expect(nextSort(down, "grade")).toEqual({ field: "grade", direction: "asc" });
  });
});

describe("filters", () => {
  it("knows when a value is still missing or the wrong way round", () => {
    expect(filterProblem(filter("contains", "  "))).toBe("missing");
    expect(filterProblem(filter("is_empty", null))).toBeNull();
    expect(filterProblem(filter("is", []))).toBe("missing");
    expect(filterProblem(filter("is", [""]))).toBeNull();                       // "Not set" is a value of its own
    expect(filterProblem(filter("between", ["2025-01-02", "2025-01-01"]))).toBe("reversed");
    expect(filterProblem(filter("between", ["9", "10"]))).toBeNull();           // numbers, not text
    expect(filterProblem(filter("between", ["9", ""]))).toBe("missing");
  });

  it("keeps a typed value only when the new operator takes the same kind", () => {
    expect(withOperator(filter("contains", "x"), "equals").value).toBe("x");
    expect(withOperator(filter("contains", "x"), "is_empty").value).toBeNull();
    expect(withOperator(filter("on", "2025-01-01"), "between").value).toEqual(["", ""]);
    expect(withOperator(filter("is", ["a"]), "is_not").value).toEqual(["a"]);
    expect(blankValue("is_not")).toEqual([]);
  });

  it("says the value the way the table shows it", () => {
    expect(filterValueText(filter("is_empty", null), field("work_email"), same)).toBe("");
    expect(filterValueText(filter("contains", "acme"), field("work_email"), same)).toBe('"acme"');
    expect(filterValueText(filter("between", ["2025-04-01", "2026-03-31"]), field("d", { kind: "date" }), same)).toBe("01-04-2025 – 31-03-2026");
    const choice = field("g", { kind: "choice", options: ["a", "b", "c", "d"].map(value => ({ value, label: value.toUpperCase() })) });
    expect(filterValueText(filter("is", ["a", "b", "c", "d"]), choice, same)).toBe("A, B, C +1");
  });
});

describe("views and the toolbar", () => {
  const config: DirectoryConfig = { columns: ["branch"], filters: [filter("contains", "a")], sort: null, toolbar: { status: "active", branch: "Pune" } };

  it("compares what a view keeps, ignoring the search and the order of toolbar filters", () => {
    expect(isSameConfig(config, { ...config, toolbar: { branch: "Pune", status: "active", search: "asha" } })).toBe(true);
    expect(isSameConfig(config, { ...config, columns: [] })).toBe(false);
    expect(isSameConfig(config, { ...config, sort: { field: "branch", direction: "asc" } })).toBe(false);
  });

  it.each(["all", "active", "stage:unknown", "onboarding_submitted"] as const)("brings the %s status back from the API's names", status => {
    const chosen = { ...NO_TOOLBAR_FILTERS, status, dept: "Web", employmentType: "Contract", accountAccess: "disabled" as const };
    expect(toolbarFilters(toolbarParams(chosen, "asha"))).toEqual(chosen);
  });

  it("exports the ID, the name and the table's columns in order, leaving out what may not be exported", () => {
    const available = ["full_name", "branch", "employee_id", "work_email"].map(key => ({ key, label: key, is_default: false, is_sensitive: false, is_locked: false }));
    expect([...columnsToExport(["work_email", "pan_number", "branch"], available)]).toEqual(["employee_id", "full_name", "work_email", "branch"]);
  });
});
