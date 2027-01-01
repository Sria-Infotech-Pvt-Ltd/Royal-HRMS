// @vitest-environment jsdom
// "Confirmation" in the Perform an action modal: which reason runs the full flow, what blocks it, the summary step and the single save.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const post = vi.fn();
const showToast = vi.fn();
let permissions = ["employees.edit", "employees.confirm", "payroll.view", "payroll.edit"];
let canApply = true;
let isConfirmed = false;
let needsInternshipDates = false;
let plannedFor: string | null = null;
let currentStatus = "probation";

vi.mock("@/lib/clientApi", () => ({ default: { post: (...args: unknown[]) => post(...args), get: vi.fn() } }));
vi.mock("@/lib/auth", () => ({ getStoredUser: () => ({ name: "Hr Person", designation: "HR" }) }));
vi.mock("@/hooks/usePermission", () => ({ usePermission: (codename: string) => permissions.includes(codename) }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast }) }));
vi.mock("@/hooks/usePerformActionData", () => ({
  usePerformActionData: () => ({ detail: { uuid: "u-1", employment_status: currentStatus }, currentRecord: null, managerOptions: [], separationTypeOptions: [], managerList: { loading: false, error: null, refetch: vi.fn() } }),
}));
vi.mock("@/hooks/useFetch", () => ({
  useFetch: (url: string | null) => ({
    data: url ? { can_apply: canApply, is_confirmed: isConfirmed, needs_internship_dates: needsInternshipDates, date_of_joining: "2025-06-02", designation: "Developer", structures: [{ id: "s-1", name: "Earning" }, { id: "s-2", name: "Standard" }], default_structure: "s-1", confirmation: plannedFor ? { status: "scheduled", effective_date: plannedFor } : null } : null,
    loading: false, error: null, status: null, refetch: vi.fn(), refetchQuietly: vi.fn(),
  }),
}));

import PerformActionModal from "./PerformActionModal";
import type { Employee } from "../_data";
import { performActionToday } from "@/lib/performAction";

const EMPLOYEE = { id: "E1", code: "EMP0001", firstName: "Asha", lastName: "Verma", email: "asha@example.com", employeeType: "Contract", designation: "Developer" } as Employee;
const ROW = { key: "b", label: "Basic", monthly: "24000.00", annual: "288000.00" };
const REST = { key: "s", label: "Special Allowance", monthly: "36000.00", annual: "432000.00", calculation_type: "balance_to_ctc" };
const PLAN = {
  problems: [] as string[], warnings: [] as string[], gets_new_id: true, documents: ["letter"], structure: "Earning", internship: null,
  employee: { name: "Asha Verma", employee_id: "EMP0001", employment_type: "Contract", employment_status: "probation", designation: "Developer", email: "asha@example.com" },
  breakup: {
    earnings: [ROW, REST], employer_contributions: [], employee_deductions: [],
    summary: { annual_ctc: "720000.00", gross_monthly: "60000.00", gross_annual: "720000.00", net_monthly: "56800.00", net_annual: "681600.00", net_is_estimated: true },
  },
};

function answer(plan: Partial<typeof PLAN> = {}) {
  post.mockImplementation((url: string) => Promise.resolve({
    data: url.endsWith("/preview/") ? { data: { ...PLAN, ...plan } } : { message: "Employee confirmed. Employee ID: 7700001." },
  }));
}

function open(reason: string) {
  const onApplied = vi.fn(), onClose = vi.fn();
  render(<PerformActionModal employee={EMPLOYEE} initialActionType="confirmation" onApplied={onApplied} onClose={onClose} />);
  fireEvent.change(screen.getByDisplayValue("Select a reason"), { target: { value: reason } });
  return { onApplied, onClose };
}
const typeCtc = (value: string) => fireEvent.change(screen.getByLabelText(/Annual CTC/), { target: { value } });
const button = (name: string) => screen.getByRole("button", { name }) as HTMLButtonElement;
const saves = () => post.mock.calls.filter(([url]) => (url as string).endsWith("/confirm/"));

beforeEach(() => {
  post.mockReset(); showToast.mockReset(); canApply = true; isConfirmed = false; needsInternshipDates = false; plannedFor = null; currentStatus = "probation";
  permissions = ["employees.edit", "employees.confirm", "payroll.view", "payroll.edit"];
  answer();
});
afterEach(cleanup);

describe("Confirmation in the Perform an action modal", () => {
  it.each(["extended_probation", "other"])("does not ask for a salary when the reason is %s", async reason => {
    const { onApplied } = open(reason);
    expect(screen.queryByLabelText(/Annual CTC/)).toBeNull();
    fireEvent.click(button("Apply action"));
    await waitFor(() => expect(onApplied).toHaveBeenCalled());
    expect(saves()[0][1]).toEqual({ effective_date: expect.any(String), reason });
  });

  it("shows payroll's breakup, then a summary, and saves only after the final confirmation", async () => {
    const { onApplied } = open("probation_completed");
    expect(button("Apply action").disabled).toBe(true);
    expect((screen.getByLabelText("Designation") as HTMLInputElement).value).toBe("Developer");
    typeCtc("720000");
    await screen.findByText("₹24,000");
    expect(screen.getByText("40% of CTC")).toBeTruthy();       // 2,88,000 of 7,20,000, to compare with the salary structure
    expect(screen.getByText("Remaining CTC (60%)")).toBeTruthy();   // the words Payroll Configuration uses
    fireEvent.click(button("Apply action"));
    expect(screen.getByText("CHECK BEFORE YOU CONFIRM")).toBeTruthy();
    expect(screen.getByText("asha@example.com")).toBeTruthy();
    expect(saves()).toHaveLength(0);
    fireEvent.click(button("Confirm employee"));
    await waitFor(() => expect(onApplied).toHaveBeenCalled());
    expect(saves()).toHaveLength(1);
    expect(saves()[0][1]).toMatchObject({ reason: "probation_completed", annual_ctc: "720000", salary_structure: "s-1", request_key: expect.stringMatching(/^[0-9a-f-]{36}$/) });
    expect(showToast).toHaveBeenCalledWith("Employee confirmed. Employee ID: 7700001.", "success");
  });

  /** The dialog with 1 January 2099 as the effective date, on its summary step. */
  async function reviewLaterDate() {
    const callbacks = open("probation_completed");
    const today = performActionToday().split("-").reverse().join("-");
    fireEvent.change(screen.getByDisplayValue(today), { target: { value: "01-01-2099" } });
    typeCtc("720000");
    await screen.findByText("₹24,000");
    fireEvent.click(button("Apply action"));
    return callbacks;
  }
  const choice = (name: RegExp) => screen.getByRole("radio", { name }) as HTMLInputElement;

  it("applies at once even when the effective date is later", async () => {
    const { onApplied } = await reviewLaterDate();
    expect(choice(/^Now: the permanent ID/).checked).toBe(true);
    fireEvent.click(button("Confirm employee"));
    await waitFor(() => expect(onApplied).toHaveBeenCalled());
    expect(saves()[0][1]).toMatchObject({ effective_date: "2099-01-01", apply_now: true });
  });

  it("waits for the date only when HR chooses that, and then says so on the button", async () => {
    const { onApplied } = await reviewLaterDate();
    fireEvent.click(choice(/nothing changes until then/));
    expect(screen.queryByRole("button", { name: "Confirm employee" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /^Schedule for/ }));
    await waitFor(() => expect(onApplied).toHaveBeenCalled());
    expect(saves()[0][1]).toMatchObject({ effective_date: "2099-01-01", apply_now: false });
  });

  it("does not ask when it should happen for today's date, and says when a plan is already waiting", async () => {
    plannedFor = "2099-01-01";
    open("probation_completed");
    expect(screen.getByText(/^Already planned for/)).toBeTruthy();
    typeCtc("720000");
    await screen.findByText("₹24,000");
    fireEvent.click(button("Apply action"));
    expect(screen.queryByRole("radio")).toBeNull();
  });

  it("keeps the same request key when a failed save is tried again", async () => {
    open("probation_completed");
    typeCtc("720000");
    await screen.findByText("₹24,000");
    fireEvent.click(button("Apply action"));
    post.mockRejectedValueOnce({ response: { data: { message: "The connection was lost." } } });
    fireEvent.click(button("Confirm employee"));
    await screen.findByText("The connection was lost.");
    fireEvent.click(button("Confirm employee"));
    await waitFor(() => expect(saves()).toHaveLength(2));
    expect(saves()[0][1].request_key).toBe(saves()[1][1].request_key);
  });

  it("lists what blocks the confirmation and keeps Apply off", async () => {
    answer({ problems: ["No statutory rules are set up for Fixture State."] });
    open("probation_completed");
    typeCtc("720000");
    await screen.findByText("No statutory rules are set up for Fixture State.");
    expect(button("Apply action").disabled).toBe(true);
    expect(button("Offer letter").disabled).toBe(true);
  });

  it("turns Apply on when HR comes back after putting the problem right in another tab", async () => {
    answer({ problems: ["No statutory rules are set up for Fixture State."] });
    open("probation_completed");
    typeCtc("720000");
    await screen.findByText("No statutory rules are set up for Fixture State.");
    answer();
    fireEvent.focus(window);
    await waitFor(() => expect(button("Apply action").disabled).toBe(false));
  });

  it("only mentions a document that is switched off, and leaves Apply on", async () => {
    answer({ warnings: ["The offer letter was switched off, so it is not sent."], documents: [] });
    open("probation_completed");
    typeCtc("720000");
    await screen.findByText("The offer letter was switched off, so it is not sent.");
    expect(button("Apply action").disabled).toBe(false);
    expect(screen.queryByText("This employee cannot be confirmed yet")).toBeNull();
  });

  it("asks an intern's missing internship dates, and sends them only when both are there", async () => {
    needsInternshipDates = true;
    const { onApplied } = open("probation_completed");
    typeCtc("720000");
    await screen.findByText("₹24,000");
    expect((screen.getByLabelText("Internship from") as HTMLInputElement).value).toBe("02-06-2025");     // the joining date, to be corrected
    expect(post.mock.calls.at(-1)?.[1]).not.toHaveProperty("internship_start");
    expect(button("Apply action").disabled).toBe(false);                                                  // the dates are optional
    fireEvent.change(screen.getByLabelText("Internship to"), { target: { value: "30-11-2025" } });
    await waitFor(() => expect(post.mock.calls.at(-1)?.[1]).toMatchObject({ internship_start: "2025-06-02", internship_end: "2025-11-30" }));
    await screen.findByText("₹24,000");
    fireEvent.click(button("Apply action"));
    fireEvent.click(button("Confirm employee"));
    await waitFor(() => expect(onApplied).toHaveBeenCalled());
    expect(saves()[0][1]).toMatchObject({ internship_start: "2025-06-02", internship_end: "2025-11-30" });
  });

  it("does not ask for internship dates when they are on record or there was no internship", () => {
    open("probation_completed");
    expect(screen.queryByLabelText("Internship from")).toBeNull();
  });

  it("tells somebody without access to salaries that they cannot do this", () => {
    canApply = false;
    open("probation_completed");
    expect(screen.queryByLabelText(/Annual CTC/)).toBeNull();
    expect(screen.getByText(/It needs permission to confirm employees/)).toBeTruthy();
    expect(button("Apply action").disabled).toBe(true);
  });

  it("asks for the salary of a contract employee who is only marked confirmed, and makes them permanent", async () => {
    currentStatus = "confirmed";
    answer({ employee: { ...PLAN.employee, employment_status: "confirmed" } });
    const { onApplied } = open("probation_completed");
    expect(screen.queryByText("Confirmed → Confirmed")).toBeNull();
    typeCtc("720000");
    await screen.findByText("₹24,000");
    fireEvent.click(button("Apply action"));
    expect(screen.getByText("Contract → Permanent")).toBeTruthy();
    fireEvent.click(button("Confirm employee"));
    await waitFor(() => expect(onApplied).toHaveBeenCalled());
    expect(saves()).toHaveLength(1);
  });

  it("points to Pay change when the employee is already confirmed and permanent", () => {
    isConfirmed = true; currentStatus = "confirmed";
    open("probation_completed");
    expect(screen.queryByLabelText(/Annual CTC/)).toBeNull();
    expect(screen.getByText(/choose the action Pay change/)).toBeTruthy();
    expect(button("Apply action").disabled).toBe(true);
  });

  it("only sends a request when a reporting manager uses it", async () => {
    permissions = ["employees.raise_action"];
    const { onApplied } = open("probation_completed");
    expect(screen.queryByLabelText(/Annual CTC/)).toBeNull();
    fireEvent.click(button("Raise for approval"));
    await waitFor(() => expect(onApplied).toHaveBeenCalled());
    expect(saves()).toHaveLength(0);
  });
});
