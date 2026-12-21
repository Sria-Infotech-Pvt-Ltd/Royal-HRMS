// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

const changeBranch = vi.fn();
let summaryData: { branches: string[]; blocked: number } | null = null;

vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string) => text }));
vi.mock("@/hooks/usePermission", () => ({ usePermission: () => true }));
vi.mock("@/hooks/useFetch", () => ({ useFetch: () => ({ data: [], loading: false, error: null, refetch: vi.fn() }) }));
vi.mock("@/hooks/useSalarySetup", () => ({
  useSalarySetup: () => ({
    list: { data: { results: [], count: 0, page: 1, total_pages: 1 }, loading: false, error: null },
    summary: { data: summaryData },
    search: "", setSearch: vi.fn(), status: "all", changeStatus: vi.fn(), branch: "", changeBranch, page: 1, setPage: vi.fn(),
    save: vi.fn(), correctEffectiveFrom: vi.fn(), setPayrollActive: vi.fn(),
  }),
}));

import SalarySetupTab from "./SalarySetupTab";

afterEach(() => { cleanup(); summaryData = null; changeBranch.mockReset(); });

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
});
