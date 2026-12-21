// @vitest-environment jsdom
// Salary Setup > Edit: a changed Effective From with the same pay is saved as a correction of the current record, never
// dropped as "no change"; a new CTC adds a new record. The date of joining is not edited here (Employee directory only).
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { SalaryEditChanges, SalarySetupRow } from "@/types/salarySetup";
import SalaryAssignModal from "./SalaryAssignModal";

const EMPLOYEE: SalarySetupRow = {
  uuid: "employee-uuid", employee_id: "EMP00071", full_name: "Test Person", department: "Ops", branch: "Pune Office",
  salary: {
    id: "record-id", annual_ctc: "1100000.00", monthly_ctc: "91666.67", effective_from: "2024-07-06",
    salary_structure: null, structure_name: null, reason_note: "", annual_variable_pay: "0.00",
  },
  state: "configured", payroll_ready: true, payroll_active: true, blockers: [],
};

afterEach(() => cleanup());

function open() {
  const onSave = vi.fn<(changes: SalaryEditChanges) => Promise<void>>().mockResolvedValue(undefined);
  render(<SalaryAssignModal employee={EMPLOYEE} structures={[]} canChangePayrollStatus onClose={() => undefined} onSave={onSave} />);
  const dateFields = screen.getAllByPlaceholderText("DD-MM-YYYY") as HTMLInputElement[];
  return { onSave, dateFields, effective: dateFields[0] };
}

async function saved(onSave: ReturnType<typeof open>["onSave"]): Promise<SalaryEditChanges> {
  fireEvent.click(screen.getByRole("button", { name: /Save (CTC|changes)/ }));
  await waitFor(() => expect(onSave).toHaveBeenCalledTimes(1));
  return onSave.mock.calls[0][0];
}

describe("SalaryAssignModal", () => {
  it("offers Effective From as its only date (no date of joining)", () => {
    const { dateFields } = open();
    expect(dateFields).toHaveLength(1);
    expect(screen.queryByText("Date of Joining")).toBeNull();
  });

  it("corrects the record's date when only Effective From changed", async () => {
    const { onSave, effective } = open();
    fireEvent.change(effective, { target: { value: "01-07-2024" } });
    expect(await saved(onSave)).toEqual({ salary: null, correctedEffectiveFrom: "2024-07-01", payrollActive: null });
  });

  it("adds a new salary when the CTC changes, with the new Effective From", async () => {
    const { onSave, effective } = open();
    fireEvent.change(screen.getByPlaceholderText("e.g. 600000"), { target: { value: "1200000" } });
    fireEvent.change(effective, { target: { value: "01-12-2026" } });
    expect(await saved(onSave)).toEqual({
      // Variable pay is part of Annual CTC and is sent with it; this employee has none.
      salary: { annual_ctc: "1200000", annual_variable_pay: "0", effective_from: "2026-12-01", salary_structure: null },
      correctedEffectiveFrom: null, payrollActive: null,
    });
  });
});
