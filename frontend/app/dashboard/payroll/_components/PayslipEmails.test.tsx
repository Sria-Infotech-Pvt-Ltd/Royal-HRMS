// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { PayslipEmailSummary } from "@/types/payroll";

vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string, params?: Record<string, string | number>) => text.replace(/\{(\w+)\}/g, (_, key: string) => String(params?.[key] ?? "")) }));

import { PayslipDispatchNotice, PayslipEmailBadge, PayslipEmailNotice } from "./PayslipEmails";

afterEach(cleanup);

const REFUSED = "Connection unexpectedly closed";
const INTERNAL_DISPATCH = "Payslips processed successfully. Email notifications are temporarily disabled. You can continue to mark this payroll as paid.";

function summary(counts: Partial<PayslipEmailSummary> = {}): PayslipEmailSummary {
  return { sent: 0, failed: 0, sending: 0, not_sent: 0, no_email: 0, skipped: 0, latest_error: "", ...counts };
}

function notice(
  counts: Partial<PayslipEmailSummary>,
  props: { isResending?: boolean; resendError?: string | null; canResend?: boolean } = {},
) {
  const onResend = vi.fn();
  const view = render(
    <PayslipEmailNotice
      summary={summary(counts)}
      canResend={props.canResend ?? true}
      isResending={props.isResending ?? false}
      resendError={props.resendError ?? null}
      onResend={onResend}
    />,
  );
  return { onResend, view };
}

describe("PayslipEmailBadge", () => {
  it("shows whether the payslip's email went out, with the mail server's reason on a failure", () => {
    render(<><PayslipEmailBadge status="sent" /><PayslipEmailBadge status="failed" error={REFUSED} /></>);
    expect(screen.getByText("Emailed")).toBeTruthy();
    expect(screen.getByText("Email failed").closest("span")?.getAttribute("title")).toBe(REFUSED);
  });

  it("shows a dash before the payslip is dispatched", () => {
    render(<PayslipEmailBadge status={null} />);
    expect(screen.getByText("—")).toBeTruthy();
  });

  it("shows a skipped email as Skipped, never as Emailed", () => {
    render(<PayslipEmailBadge status="skipped" />);
    expect(screen.getByText("Skipped")).toBeTruthy();
    expect(screen.queryByText("Emailed")).toBeNull();
  });
});

describe("PayslipEmailNotice", () => {
  it("counts the emails that did not go out, gives the mail server's reason and offers a resend", () => {
    const { onResend } = notice({ sent: 3, failed: 1, not_sent: 1, latest_error: REFUSED });
    expect(screen.getByText("Payslip emails not sent: 2")).toBeTruthy();
    expect(screen.getByText(`Mail server said: ${REFUSED}`)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Resend emails/ }));
    expect(onResend).toHaveBeenCalledTimes(1);
  });

  it("disables the button while the resend is on its way", () => {
    notice({ failed: 1 }, { isResending: true });
    const button = screen.getByRole("button", { name: /Resending/ });
    expect(button.hasAttribute("disabled")).toBe(true);
  });

  it("says when emails are still going out, without offering a resend for them", () => {
    notice({ sent: 1, sending: 3 });
    expect(screen.getByRole("status").textContent).toContain("Payslip emails still going out: 3.");
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("shows nothing once every email went out, or when every email was skipped", () => {
    const { view } = notice({ sent: 4 });
    expect(view.container.textContent).toBe("");
    cleanup();
    const skipped = notice({ skipped: 4 });
    expect(skipped.view.container.textContent).toBe("");
  });

  it("shows why a resend was refused", () => {
    notice({ sent: 4 }, { resendError: "Every dispatched payslip has been emailed or is still being sent." });
    expect(screen.getByText("Every dispatched payslip has been emailed or is still being sent.")).toBeTruthy();
  });

  it("offers no resend while payslip emails are switched off, and says why", () => {
    notice({ failed: 2, latest_error: REFUSED }, { canResend: false });
    expect(screen.getByText("Payslip emails not sent: 2")).toBeTruthy();
    expect(screen.getByText("Email notifications are temporarily disabled, so payslip emails cannot be resent now.")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });
});

describe("PayslipDispatchNotice", () => {
  it("says the payslips were processed without email, and until when employees can raise queries", () => {
    render(<PayslipDispatchNotice isDispatched isEmailSkipped queryWindowClosesAt="2026-12-12T09:00:00Z" />);
    const banner = screen.getByRole("status");
    expect(banner.textContent).toContain(INTERNAL_DISPATCH);
    expect(banner.textContent).toContain("Employees can view their payslips in the portal and raise queries until 12-12-2026.");
    expect(screen.queryByText(/All payslips dispatched/)).toBeNull();
  });

  it("keeps the usual message when the payslips were emailed", () => {
    render(<PayslipDispatchNotice isDispatched isEmailSkipped={false} queryWindowClosesAt="2026-12-12T09:00:00Z" />);
    expect(screen.getByText("All payslips dispatched. Employees have until 12-12-2026 to raise queries.")).toBeTruthy();
    expect(screen.queryByText(INTERNAL_DISPATCH)).toBeNull();
  });

  it("shows nothing before dispatch", () => {
    const view = render(<PayslipDispatchNotice isDispatched={false} isEmailSkipped={false} queryWindowClosesAt={null} />);
    expect(view.container.textContent).toBe("");
  });
});
