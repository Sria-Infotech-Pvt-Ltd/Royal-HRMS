// @vitest-environment jsdom
// An employee in a list opens their full record by employee code (the record API does not accept the uuid); a reader without
// employees.view, or a person with no code yet, gets plain text rather than a dead link.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";

vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string) => text }));
let permissions: string[] = [];
vi.mock("@/hooks/usePermission", () => ({ usePermission: (codename: string) => permissions.includes(codename) }));

import EmployeeProfileLink from "./EmployeeProfileLink";

afterEach(() => cleanup());

describe("EmployeeProfileLink", () => {
  it("links the name and code to the employee's full record", () => {
    permissions = ["employees.view"];
    render(<EmployeeProfileLink name="Asha Rao" code="EMP/1" />);
    const link = screen.getByRole("link", { name: /Asha Rao/ });
    expect(link.getAttribute("href")).toBe("/dashboard/employees?open=EMP%2F1");
    expect(link.textContent).toContain("EMP/1");
  });

  it("shows plain text without employees.view", () => {
    permissions = ["payroll.view"];
    render(<EmployeeProfileLink name="Asha Rao" code="EMP1" />);
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByText("Asha Rao")).toBeTruthy();
    expect(screen.getByText("EMP1")).toBeTruthy();
  });

  it("shows plain text for a person with no code", () => {
    permissions = ["employees.view"];
    render(<EmployeeProfileLink name="Asha Rao" code="" />);
    expect(screen.queryByRole("link")).toBeNull();
  });
});
