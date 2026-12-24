// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { API } from "@/lib/api/endpoints";

vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string) => text }));

// What the server answers for each URL the step fetches.
const responses = new Map<string, unknown>();
vi.mock("@/hooks/useFetch", () => ({
  useFetch: (url: string) => ({ data: responses.get(url) ?? null, loading: false, error: null, refetch: vi.fn() }),
}));
const post = vi.fn();
vi.mock("@/lib/clientApi", () => ({ default: { post: (...args: unknown[]) => post(...args), get: vi.fn() } }));

import BankTransferStep from "./BankTransferStep";

const CYCLE = "cycle-1";
const REASON = "3 payslip(s) are still in the employee query window, which closes on 26-12-2026 19:35.";

function renderStep(transfer: { employee_side_ready: boolean; reason: string; batch_status: "confirmed" | null }) {
  responses.set(API.payroll.cycle(CYCLE), { id: CYCLE, status: "query_window_open", pay_date: "2024-02-29" });
  responses.set(API.payroll.salaryTransferStatus(CYCLE), { ...transfer, item_count: 3, payslip_count: 3, total_net_pay: "300.00" });
  render(<BankTransferStep cycleId={CYCLE} onNext={vi.fn()} onBack={vi.fn()} />);
}
const button = (name: string) => screen.getByRole("button", { name }) as HTMLButtonElement;

afterEach(() => { cleanup(); responses.clear(); post.mockReset(); });

describe("BankTransferStep", () => {
  it("locks both payment buttons during the employee query window and says why", () => {
    renderStep({ employee_side_ready: false, reason: REASON, batch_status: null });
    expect(button("Confirm Salary Transfer").disabled).toBe(true);
    expect(button("Mark All Paid").disabled).toBe(true);
    expect(screen.getByRole("status").textContent).toBe(REASON);
    fireEvent.click(button("Mark All Paid"));
    expect(post).not.toHaveBeenCalled();
  });

  it("opens the transfer first, and Mark All Paid only once the transfer is confirmed", () => {
    renderStep({ employee_side_ready: true, reason: "", batch_status: null });
    expect(button("Confirm Salary Transfer").disabled).toBe(false);
    expect(button("Mark All Paid").disabled).toBe(true);
    cleanup();
    renderStep({ employee_side_ready: true, reason: "", batch_status: "confirmed" });
    expect(button("Mark All Paid").disabled).toBe(false);
  });
});
