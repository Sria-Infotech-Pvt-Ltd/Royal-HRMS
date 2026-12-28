// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

const changeBranch = vi.fn();
const refresh = vi.fn();
let rows: unknown[] = [];
let summaryData: { branches: string[]; blocked: number } | null = null;

vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string) => text }));
vi.mock("@/hooks/usePermission", () => ({ usePermission: () => true }));
vi.mock("@/hooks/useFetch", () => ({ useFetch: () => ({ data: [], loading: false, error: null, refetch: vi.fn() }) }));
vi.mock("@/hooks/useSalarySetup", () => ({
  useSalarySetup: () => ({
    list: { data: { results: rows, count: rows.length, page: 1, total_pages: 1 }, loading: false, error: null },
    summary: { data: summaryData },
    search: "", setSearch: vi.fn(), status: "all", changeStatus: vi.fn(), branch: "", changeBranch, page: 1, setPage: vi.fn(),
    save: vi.fn(), correctEffectiveFrom: vi.fn(), setPayrollActive: vi.fn(), refresh,
  }),
}));

import SalarySetupTab from "./SalarySetupTab";

vi.mock("./SalaryAssignModal", () => ({
  default: ({ employee, opensHistory, onHistoryDeleted }: { employee: { full_name: string }; opensHistory?: boolean; onHistoryDeleted?: (message: string) => void }) => (
    <div>
      <p>{`dialog ${employee.full_name} history ${opensHistory}`}</p>
      <button type="button" onClick={() => onHistoryDeleted?.("Past salary deleted: 01 Jun 2025.")}>delete past salary</button>
    </div>
  ),
}));

afterEach(() => { cleanup(); summaryData = null; rows = []; changeBranch.mockReset(); refresh.mockReset(); });

describe("SalarySetupTab", () => {
  it("says it is for permanent employees only, and says so again when nobody eligible is found", () => {
    render(<SalarySetupTab />);
    expect(screen.getByText("Salary Setup is available for permanent employees only.")).toBeTruthy();
    expect(screen.getByText("No eligible permanent employees found.")).toBeTruthy();
  });

  it("offers the branches in the user's scope and filters by the one chosen", () => {
    summaryData = { branches: ["Chennai Office", "Pune Office"], blocked: 0 };
    render(<SalarySetupTab />);
    const select = screen.getByLabelText("Filter by branch");
    const options = Array.from(select.querySelectorAll("option")).map(option => option.textContent);
    expect(options).toEqual(["All branches", "Chennai Office", "Pune Office"]);
    fireEvent.change(select, { target: { value: "Pune Office" } });
    expect(changeBranch).toHaveBeenCalledWith("Pune Office");
  });

  const person = (name: string, salaries: number) => ({
    uuid: name, employee_id: name, full_name: name, department: "", branch: "", state: "configured", payroll_ready: true, payroll_active: true, blockers: [],
    salary_record_count: salaries, salary: { annual_ctc: "480000", monthly_ctc: "40000", effective_from: "2024-04-01", structure_name: null },
  });

  it("shows the effective date as DD/MM/YYYY, and a dash for someone with no salary", () => {
    rows = [person("One", 1), { ...person("Two", 0), salary: null }];
    const { container } = render(<SalarySetupTab />);
    const dates = Array.from(container.querySelectorAll('td[data-label="Effective From"]')).map(cell => cell.textContent);
    expect(dates).toEqual(["01/04/2024", "—"]);
  });

  it("closes the dialog, reloads the list and shows the server's message after a past salary was deleted", () => {
    rows = [person("Two", 2)];
    render(<SalarySetupTab />);
    fireEvent.click(screen.getByRole("button", { name: "Salary history ({count})" }));
    fireEvent.click(screen.getByRole("button", { name: "delete past salary" }));
    expect(screen.queryByText("dialog Two history true")).toBeNull();
    expect(refresh).toHaveBeenCalledOnce();
    expect(screen.getByText("Past salary deleted: 01 Jun 2025.")).toBeTruthy();
  });

  it("links to the salary history of someone with more than one salary, and only of them", () => {
    rows = [person("One", 1), person("Two", 2)];
    render(<SalarySetupTab />);
    const links = screen.getAllByRole("button", { name: "Salary history ({count})" });
    expect(links).toHaveLength(1);
    fireEvent.click(links[0]);
    expect(screen.getByText("dialog Two history true")).toBeTruthy();
    fireEvent.click(screen.getAllByRole("button", { name: "Edit" })[0]);
    expect(screen.getByText("dialog One history false")).toBeTruthy();
  });
});
