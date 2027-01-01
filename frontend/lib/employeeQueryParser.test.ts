import { describe, expect, it } from "vitest";
import { answerTo, countRequest, readingsOf } from "./employeeAssist";
import { NO_TOOLBAR_FILTERS, type ToolbarFilters } from "./employeeDirectoryToolbar";
import { parseEmployeeQuery, type EmployeeQuery } from "./employeeQueryParser";
import type { DirectoryField, DirectoryFilter } from "@/types/employeeDirectory";

const field = (key: string, operators: DirectoryField["operators"]): [string, DirectoryField] =>
  [key, { key, label: key, kind: "text", operators, options: [], is_sortable: true, is_sensitive: false, is_masked: false }];
const FIELDS = new Map([field("date_of_joining", ["on", "between"]), field("gender", ["is", "is_not"]), field("reporting_manager", ["contains", "is_empty"]), field("designation", ["contains"])]);
const DEPARTMENTS = ["Admissions & Student Services", "Automation", "Cloud & DevOps", "Contract Management", "HR Operations", "Mobile", "Product QA", "Product Design"];
const BRANCHES = ["Kondapur", "Kondapur Annex", "South Branch"];
const TODAY = new Date(2026, 2, 31);   // Tuesday 31 March 2026

const ask = (question: string, fields = FIELDS) => parseEmployeeQuery(question, { departments: DEPARTMENTS, branches: BRANCHES, fields, today: TODAY });
const answer = (toolbar: Partial<ToolbarFilters>, text = "", filters: DirectoryFilter[] = []): EmployeeQuery => ({ toolbar: { ...NO_TOOLBAR_FILTERS, ...toolbar }, filters, text });

describe("what a question means", () => {
  it.each<[string, Partial<ToolbarFilters>, string?]>([
    ["show all active employees", { status: "active" }],
    ["who is on notice?", { status: "notice_period" }],
    ["not active employees", { status: "inactive" }],
    ["people who left", { status: "inactive" }],
    ["new joiners", { status: "onboarding" }],
    ["employees yet to join", { status: "stage:pre_joining" }],
    ["permanent employees", { employmentType: "Permanent" }],
    ["Part-time staff in Mobile", { employmentType: "Part-Time", dept: "Mobile" }],
    ["interns in the mobile department", { employmentType: "Intern", dept: "Mobile" }],
    ["disabled accounts", { accountAccess: "disabled" }],
    ["active permanent employees in cloud and devops at Kondapur", { status: "active", employmentType: "Permanent", dept: "Cloud & DevOps", branch: "Kondapur" }],
    ["employees in Kondapur branch", { branch: "Kondapur" }],
    ["everyone in Kondapur Annex", { branch: "Kondapur Annex" }],
    ["list everyone in HR", { dept: "HR Operations" }],
    ["human resources team", { dept: "HR Operations" }],
    ["devops people", { dept: "Cloud & DevOps" }],
    ["employees in Contract Management", { dept: "Contract Management" }],
    ["all employees", {}],
    ["show Asha Rao", {}, "Asha Rao"],
    ["asha@example.com", {}, "asha@example.com"],
    ["employee id EMP-0042", {}, "EMP-0042"],
    ["consultants in South Branch", { branch: "South Branch" }, "consultants"],
  ])("%s", (question, toolbar, text) => {
    expect(ask(question)).toEqual(answer(toolbar, text));
  });

  it("matches whole words only, and leaves a name that fits several departments to the search", () => {
    expect(parseEmployeeQuery("people with mobiles", { departments: ["IT", "Mobile"], branches: [], fields: FIELDS, today: TODAY })).toEqual(answer({}, "mobiles"));
    expect(ask("product people")).toEqual(answer({}, "product"));
  });

  it("does not quietly ignore a word that turns the question round", () => {
    expect(ask("employees not in Mobile").text).toBe("not");
  });
});

describe("joining dates", () => {
  it.each([
    ["employees who joined this month", "2026-03-01", "2026-03-31"],
    ["new joiners last month", "2026-02-01", "2026-02-28"],
    ["hired this year", "2026-01-01", "2026-12-31"],
    ["who joined in 2024?", "2024-01-01", "2024-12-31"],
    ["joined in December", "2025-12-01", "2025-12-31"],
    ["joined in feb 2024", "2024-02-01", "2024-02-29"],
    ["joiners this week", "2026-03-30", "2026-04-05"],
    ["joined last week", "2026-03-23", "2026-03-29"],
    ["joined in the last 30 days", "2026-03-01", "2026-03-31"],
    ["joined in the last 1 months", "2026-02-28", "2026-03-31"],
  ])("%s", (question, from, to) => {
    expect(ask(question)).toEqual(answer({}, "", [{ field: "date_of_joining", op: "between", value: [from, to] }]));
  });

  it("goes together with the other filters", () => {
    expect(ask("permanent employees at Kondapur who joined this month")).toEqual(
      answer({ employmentType: "Permanent", branch: "Kondapur" }, "", [{ field: "date_of_joining", op: "between", value: ["2026-03-01", "2026-03-31"] }]));
  });
});

describe("fields that need their own permission", () => {
  it("uses gender and a missing manager only for somebody who may filter by them", () => {
    expect(ask("women in Mobile")).toEqual(answer({ dept: "Mobile" }, "", [{ field: "gender", op: "is", value: ["female"] }]));
    expect(ask("employees without a reporting manager")).toEqual(answer({}, "", [{ field: "reporting_manager", op: "is_empty", value: null }]));
    expect(ask("women in Mobile", new Map())).toEqual(answer({ dept: "Mobile" }, "women"));
  });
});

describe("a word that names no filter", () => {
  const query = ask("developers in Mobile");

  it("is a name, ID or email, or else a position", async () => {
    const [asName, asPosition] = readingsOf(query);
    expect(countRequest(asName)).toEqual({ columns: [], filters: [], sort: null, toolbar: { search: "developers", department: "Mobile" }, page: 1, page_size: 1 });
    expect(asPosition.filters).toEqual([{ field: "designation", op: "contains", value: "developer" }]);
    expect(await answerTo(query, async reading => (reading.search ? 0 : 3))).toEqual({ reading: asPosition, count: 3 });
    expect(await answerTo(query, async () => 2)).toEqual({ reading: asName, count: 2 });
  });

  it("says so when nobody matches, and when the count could not be asked for", async () => {
    expect((await answerTo(query, async () => 0)).count).toBe(0);
    expect(await answerTo(query, () => Promise.reject(new Error("offline")))).toEqual({ reading: readingsOf(query)[0], count: null });
  });
});
