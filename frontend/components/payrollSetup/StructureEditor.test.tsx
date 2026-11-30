// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { SalaryStructure } from "@/types/payrollSetup";

const send = vi.hoisted(() => vi.fn());
vi.mock("@/hooks/usePayrollSetup", () => ({
  useSetupSend: () => ({ send, isSending: false }),
  useFormulaCheck: () => null,
  useSetupList: () => ({
    rows: [
      { id: "c1", abbreviation: "BASIC", name: "Basic", type: "earning", is_active: true, formula: "base * 0.5", condition: "", default_amount: null },
      { id: "c2", abbreviation: "PF", name: "Provident fund", type: "deduction", is_active: true, formula: "BASIC * 0.12", condition: "", default_amount: null },
    ],
    loading: false, refetch: vi.fn(),
  }),
}));

import StructureEditor from "./StructureEditor";

const base: SalaryStructure = {
  id: "s1", code: "STD", name: "Standard", description: "", payroll_frequency: "monthly", version: 1, status: "draft", status_label: "Draft",
  copied_from_code: null, submitted_at: null, cancelled_at: null,
  rows: [
    { abbreviation: "PF", formula: "", condition: "", amount: null, sequence: 1 },
    { abbreviation: "BASIC", formula: "", condition: "", amount: null, sequence: 1 },
  ],
};

beforeEach(() => send.mockReset());
afterEach(cleanup);

describe("StructureEditor", () => {
  it("shows earnings before deductions and saves the rows in that order", async () => {
    send.mockResolvedValue({ ok: true, data: { problems: [] }, message: "", fieldErrors: {}, problems: [] });
    render(<StructureEditor structure={base} canEdit onClose={() => {}} onChanged={() => {}} />);
    const codes = screen.getAllByText(/^(BASIC|PF)$/).map(node => node.textContent);
    expect(codes).toEqual(["BASIC", "PF"]);
    fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
    await vi.waitFor(() => expect(send).toHaveBeenCalledTimes(2));
    const rowsCall = send.mock.calls.find(call => call[0] === "put");
    expect(rowsCall?.[2].rows.map((row: { abbreviation: string }) => row.abbreviation)).toEqual(["BASIC", "PF"]);
    expect(await screen.findByText(/can be submitted/)).toBeTruthy();
  });

  it("a submitted structure is locked: no Submit, and Copy as new version is offered", () => {
    render(<StructureEditor structure={{ ...base, status: "published", status_label: "Submitted" }} canEdit onClose={() => {}} onChanged={() => {}} />);
    expect(screen.queryByRole("button", { name: "Submit" })).toBeNull();
    expect(screen.getByRole("button", { name: "Copy as new version" })).toBeTruthy();
    expect(screen.getByText("This structure is locked")).toBeTruthy();
  });

  it("lists every problem the server gives when submitting fails", async () => {
    send.mockImplementation((method: string) => Promise.resolve(method === "post"
      ? { ok: false, data: null, message: "x", fieldErrors: {}, problems: ['Pf (PF): formula "HRA" - "HRA" is not a component in this structure or a known value.'] }
      : { ok: true, data: { problems: [] }, message: "", fieldErrors: {}, problems: [] }));
    render(<StructureEditor structure={base} canEdit onClose={() => {}} onChanged={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Submit" }));
    expect(await screen.findByText(/is not a component in this structure/)).toBeTruthy();
  });
});
