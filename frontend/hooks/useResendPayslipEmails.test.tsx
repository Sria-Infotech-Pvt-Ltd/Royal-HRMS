// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, renderHook } from "@testing-library/react";
import { API } from "@/lib/api/endpoints";

const post = vi.fn();
vi.mock("@/lib/clientApi", () => ({ default: { post: (...args: unknown[]) => post(...args) } }));

import { useResendPayslipEmails } from "./useResendPayslipEmails";

afterEach(() => { cleanup(); post.mockReset(); });

describe("useResendPayslipEmails", () => {
  it("asks the server to email the cycle's undelivered payslips again, then refetches", async () => {
    post.mockResolvedValue({ data: { success: true, message: "", data: { count: 2 } } });
    const onQueued = vi.fn();
    const { result } = renderHook(() => useResendPayslipEmails("cycle-1", onQueued));

    await act(() => result.current.resend());

    expect(post).toHaveBeenCalledWith(API.payroll.resendPayslipEmails("cycle-1"));
    expect(onQueued).toHaveBeenCalledTimes(1);
    expect(result.current.resendError).toBeNull();
    expect(result.current.isResending).toBe(false);
  });

  it("shows the server's reason when it refuses, and does not refetch", async () => {
    post.mockRejectedValue({ message: "Every dispatched payslip has been emailed or is still being sent.", status: 400 });
    const onQueued = vi.fn();
    const { result } = renderHook(() => useResendPayslipEmails("cycle-1", onQueued));

    await act(() => result.current.resend());

    expect(result.current.resendError).toBe("Every dispatched payslip has been emailed or is still being sent.");
    expect(onQueued).not.toHaveBeenCalled();
    expect(result.current.isResending).toBe(false);
  });
});
