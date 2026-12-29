import { existsSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { API } from "@/lib/api/endpoints";
import { MESSAGES } from "@/lib/i18n/allMessages";
import { isMasterKind, kindsCreatedBy, MASTER_DATA, MASTER_DATA_PARAM, masterAddHref, type MasterKind } from "./masterData";

const KINDS = Object.keys(MASTER_DATA) as MasterKind[];   // Record<MasterKind, ...>: its keys are exactly the kinds
const ADMIN = { is_superuser: true };

describe("where each kind of master data is maintained", () => {
  it.each(KINDS.filter(kind => MASTER_DATA[kind].href !== null))("%s opens a page that exists", kind => {
    const href = MASTER_DATA[kind].href ?? "";
    const folder = path.resolve(__dirname, "../app", `.${href.split("?")[0]}`);
    expect(existsSync(path.join(folder, "page.tsx")), folder).toBe(true);
  });

  it("names every kind in every language", () => {
    for (const [code, messages] of Object.entries(MESSAGES)) {
      expect(KINDS.filter(kind => !(MASTER_DATA[kind].label in messages)), code).toEqual([]);
    }
  });

  it("tells the page which kind is wanted, keeping the tab it has to open on", () => {
    expect(masterAddHref("branch", ADMIN)).toBe(`/dashboard/branches?${MASTER_DATA_PARAM}=branch`);
    expect(masterAddHref("allowance", ADMIN)).toBe(`/dashboard/settings/payroll-config?tab=allowances&${MASTER_DATA_PARAM}=allowance`);
  });
});

describe("who is offered (+) Add", () => {
  it("needs both the permission to create the record and access to the page", () => {
    expect(masterAddHref("orgUnit", { permissions: ["org_structure.create", "org_chart.view"] })).not.toBeNull();
    expect(masterAddHref("orgUnit", { permissions: ["org_structure.create"] })).toBeNull();
    expect(masterAddHref("orgUnit", { permissions: ["org_chart.view"] })).toBeNull();
  });

  it("needs every permission where the page and its API ask for different ones", () => {
    expect(masterAddHref("branch", { permissions: ["branches.view", "settings.edit"] })).toBeNull();
    expect(masterAddHref("branch", { permissions: ["branches.view", "settings.edit", "branches.create"] })).not.toBeNull();
  });

  it("offers nothing to an employee, before the login is known, or where the app has no page yet", () => {
    expect(KINDS.filter(kind => masterAddHref(kind, { permissions: ["employees.view_self"] }) !== null)).toEqual([]);
    expect(masterAddHref("branch", null)).toBeNull();
    expect(masterAddHref("workingHours", ADMIN)).toBeNull();
  });
});

describe("which save created which record", () => {
  it.each<[MasterKind, string]>([
    ["branch", API.branches.list], ["position", API.orgStructure.positions.list], ["leaveType", API.leave.policy],
    ["employee", API.hireActions.complete("8d0c5b1e")], ["emailTemplate", `${API.settings.emailTemplates}?draft=1`],
  ])("%s", (kind, url) => {
    expect(kindsCreatedBy("post", url)).toContain(kind);
    expect(kindsCreatedBy("get", url)).toEqual([]);
    expect(kindsCreatedBy("patch", url)).toEqual([]);
  });

  it("does not take an edit of one record, or another call under the same path, for a new record", () => {
    expect(kindsCreatedBy("post", API.branches.detail("12"))).toEqual([]);
    expect(kindsCreatedBy("post", API.orgStructure.positions.detail("p1"))).toEqual([]);
  });

  it("a Company Code Admin position is ready when its permissions are saved, which is a PUT", () => {
    expect(kindsCreatedBy("put", API.orgStructure.positions.permissions("p1"))).toEqual(["branchAdminPosition"]);
    expect(kindsCreatedBy("post", API.orgStructure.positions.permissions("p1"))).toEqual([]);
  });

  it("knows its own kinds only", () => {
    expect(isMasterKind("branch")).toBe(true);
    for (const other of ["toString", "", null, undefined, 3]) expect(isMasterKind(other)).toBe(false);
  });
});
