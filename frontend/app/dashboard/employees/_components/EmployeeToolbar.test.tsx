// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { EMPLOYMENT_TYPES } from "@/lib/employmentType";
import EmployeeToolbar from "./EmployeeToolbar";

afterEach(cleanup);

function mount(props: { employmentType?: string; hasActiveFilters?: boolean } = {}) {
  const onEmploymentTypeChange = vi.fn();
  const onAccountAccessChange = vi.fn();
  const onClearFilters = vi.fn();
  render(
    <EmployeeToolbar
      search="" onSearchChange={vi.fn()} onSearchSubmit={vi.fn()} searching={false}
      branch="all" branchOptions={["Branch A"]} onBranchChange={vi.fn()} isAdmin userBranch=""
      dept="all" deptOptions={["Engineering"]} onDeptChange={vi.fn()}
      employmentType={props.employmentType ?? "all"} onEmploymentTypeChange={onEmploymentTypeChange}
      status="all" statusFilters={[{ value: "all", label: "All Statuses" }, { value: "active", label: "Active" }]}
      onStatusChange={vi.fn()} accountAccess="all" onAccountAccessChange={onAccountAccessChange}
      hasActiveFilters={props.hasActiveFilters ?? false} onClearFilters={onClearFilters}
      canImport={false} onBulkImport={vi.fn()}
    />,
  );
  return {
    onEmploymentTypeChange, onAccountAccessChange, onClearFilters,
    typeSelect: screen.getByRole("combobox", { name: "Employee Type" }),
    accountSelect: screen.getByRole("combobox", { name: "Account Status" }),
  };
}

describe("EmployeeToolbar > Account Status", () => {
  it("offers All, Enabled and Disabled accounts, separate from the employment Status filter", () => {
    const { accountSelect, onAccountAccessChange } = mount();
    expect(within(accountSelect).getAllByRole("option").map(option => option.textContent))
      .toEqual(["All Accounts", "Enabled Accounts", "Disabled Accounts"]);
    expect(screen.getByRole("combobox", { name: "Status" })).not.toBe(accountSelect);
    fireEvent.change(accountSelect, { target: { value: "disabled" } });
    expect(onAccountAccessChange).toHaveBeenCalledWith("disabled");
  });
});

describe("EmployeeToolbar > Employee Type", () => {
  it("starts on All Employee Types and offers every employment type the backend accepts, plus Not assigned", () => {
    const { typeSelect } = mount();
    expect((typeSelect as HTMLSelectElement).value).toBe("all");
    const options = within(typeSelect).getAllByRole("option").map(option => option.textContent);
    expect(options).toEqual(["All Employee Types", ...EMPLOYMENT_TYPES, "Not assigned"]);
  });

  it("is a filter of its own, separate from Status, and reports the chosen type", () => {
    const { typeSelect, onEmploymentTypeChange } = mount();
    expect(screen.getByRole("combobox", { name: "Status" })).not.toBe(typeSelect);
    fireEvent.change(typeSelect, { target: { value: "Contract" } });
    expect(onEmploymentTypeChange).toHaveBeenCalledWith("Contract");
    fireEvent.change(typeSelect, { target: { value: "unassigned" } });
    expect(onEmploymentTypeChange).toHaveBeenLastCalledWith("unassigned");
  });

  it("offers Clear filters once a type is chosen", () => {
    const { onClearFilters } = mount({ employmentType: "Intern", hasActiveFilters: true });
    fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(onClearFilters).toHaveBeenCalledTimes(1);
  });
});
