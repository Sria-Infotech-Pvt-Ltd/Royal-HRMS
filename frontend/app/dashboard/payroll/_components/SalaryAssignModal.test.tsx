// @vitest-environment jsdom
// Salary Setup > Edit: a changed Effective From with the same pay is saved as a correction of the current record, never
// dropped as "no change"; a new CTC adds a new record. The date of joining is not edited here (Employee directory only).
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { SalaryEditChanges, SalarySetupRow } from "@/types/salarySetup";
import type { AffectedPeriod, SalaryImpact } from "@/types/salaryHistory";
import SalaryAssignModal from "./SalaryAssignModal";

const server = vi.hoisted(() => ({ post: vi.fn(), get: vi.fn() }));
vi.mock("@/lib/clientApi", () => ({ default: server }));

const figures = (gross: string, net: string) => ({ gross_earnings: gross, total_deductions: "3200.00", employer_contributions_total: "5020.00", net_pay: net });
function period(cycleId: string, month: string, changes: Partial<AffectedPeriod>): AffectedPeriod {
  return {
    cycle_id: cycleId, cycle_start: `2026-${month}-01`, cycle_end: `2026-${month}-28`, state: "draft", has_payslip: true, can_recompute: true,
    arrears_amount: "0", note: "", old: figures("50000.00", "46800.00"), revised: figures("60000.00", "56800.00"),
    difference: { gross_earnings: "10000.00", total_deductions: "0.00", employer_contributions_total: "0.00", net_pay: "10000.00" }, ...changes,
  };
}

let impact: SalaryImpact;
let refusal: unknown;
beforeEach(() => {
  impact = { unchanged: false, timeline: [], periods: [], arrears_month: "2026-12-01" };
  refusal = null;
  server.get.mockResolvedValue({ data: { data: null } });
  server.post.mockImplementation((url: string, body: { historical_correction?: boolean }) => {
    if (!url.includes("/impact/")) return new Promise(() => undefined);   // the CTC breakdown is not under test here
    return refusal && !body.historical_correction ? Promise.reject(refusal) : Promise.resolve({ data: { data: impact } });
  });
});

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
  render(<SalaryAssignModal employee={EMPLOYEE} structures={[]} structureList={{ refetch: vi.fn() }} canChangePayrollStatus onClose={() => undefined} onSave={onSave} />);
  const dateFields = screen.getAllByPlaceholderText("DD/MM/YYYY") as HTMLInputElement[];
  return { onSave, dateFields, effective: dateFields[0] };
}

async function saved(onSave: ReturnType<typeof open>["onSave"]): Promise<SalaryEditChanges> {
  // Saving waits for the review of the history and the payroll it touches.
  const save = screen.getByRole("button", { name: /Save (CTC|changes)/ }) as HTMLButtonElement;
  await waitFor(() => expect(save.disabled).toBe(false), { timeout: 3000 });
  fireEvent.click(save);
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
    fireEvent.change(effective, { target: { value: "01/07/2024" } });
    expect(await saved(onSave)).toEqual({ salary: null, correctedEffectiveFrom: "2024-07-01", payrollActive: null });
  });

  it("adds a new salary when the CTC changes, with the new Effective From", async () => {
    const { onSave, effective } = open();
    fireEvent.change(screen.getByPlaceholderText("e.g. 600000"), { target: { value: "1200000" } });
    fireEvent.change(effective, { target: { value: "01/12/2026" } });
    expect(await saved(onSave)).toEqual({
      // Variable pay is part of Annual CTC and is sent with it; this employee has none.
      salary: { annual_ctc: "1200000", annual_variable_pay: "0", effective_from: "2026-12-01", salary_structure: null,
        reason: "", reason_note: "", historical_correction: false, recompute_cycles: [], arrears_cycles: [] },
      correctedEffectiveFrom: null, payrollActive: null,
    });
  });

  it("recomputes drafts and pays arrears as ticked, and leaves an approved payroll and a recovery to the reviewer", async () => {
    impact.periods = [
      period("paid", "08", { state: "released", can_recompute: false, arrears_amount: "10000.10" }),
      period("overpaid", "09", { state: "released", can_recompute: false, arrears_amount: "-500.00" }),
      period("approved", "10", { state: "approved" }),
      period("draft", "11", {}),
    ];
    const { onSave, effective } = open();
    fireEvent.change(screen.getByLabelText("Type of change"), { target: { value: "historical" } });
    fireEvent.change(effective, { target: { value: "01/08/2023" } });
    fireEvent.change(screen.getByLabelText("Note *"), { target: { value: "Entered late" } });
    await screen.findByText("Payroll already calculated for this period", {}, { timeout: 3000 });
    expect((screen.getByLabelText("Recompute Oct 2026") as HTMLInputElement).checked).toBe(false);
    expect((screen.getByLabelText("Recover Sept 2026") as HTMLInputElement).checked).toBe(false);
    expect((await saved(onSave)).salary).toMatchObject({
      historical_correction: true, reason: "correction", reason_note: "Entered late", recompute_cycles: ["draft"],
      arrears_cycles: ["paid"], arrears_month: "2026-12-01", expected_arrears_total: "10000.10",
    });
  });

  it("asks for the date of an earlier salary instead of keeping the present one's", async () => {
    const { onSave, effective } = open();
    const type = screen.getByLabelText("Type of change");
    expect(effective.value).toBe("06/07/2024");
    fireEvent.change(type, { target: { value: "historical" } });
    expect(effective.value).toBe("");
    fireEvent.click(screen.getByRole("button", { name: /Save CTC/ }));
    expect(await screen.findByText("Choose the date this takes effect.")).toBeTruthy();
    expect(onSave).not.toHaveBeenCalled();
    fireEvent.change(type, { target: { value: "revision" } });
    expect(effective.value).toBe("06/07/2024");
  });

  it("offers a historical correction when the date is refused, and asks for a note", async () => {
    refusal = { message: "Payroll has been released.", data: { requires_historical: true } };
    const { onSave } = open();
    fireEvent.change(screen.getByPlaceholderText("e.g. 600000"), { target: { value: "1200000" } });
    fireEvent.click(await screen.findByRole("button", { name: "Make this a historical correction" }, { timeout: 3000 }));
    const save = screen.getByRole("button", { name: /Save CTC/ }) as HTMLButtonElement;
    await waitFor(() => expect(save.disabled).toBe(false), { timeout: 3000 });
    fireEvent.click(save);
    expect(await screen.findByText("Say why this historical correction is made.")).toBeTruthy();
    expect(onSave).not.toHaveBeenCalled();
  });
});
