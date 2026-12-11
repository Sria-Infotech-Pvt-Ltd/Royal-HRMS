// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, renderHook } from "@testing-library/react";
import { API } from "@/lib/api/endpoints";

const post = vi.fn();
vi.mock("@/lib/clientApi", () => ({ default: { post: (...args: unknown[]) => post(...args) } }));

import { useDispatchPayslips } from "./useDispatchPayslips";

afterEach(() => { cleanup(); post.mockReset(); });

describe("useDispatchPayslips", () => {
  it("dispatches the cycle once, then reloads the step from the server", async () => {
    post.mockResolvedValue({ data: { success: true, message: "Payslips processed.", data: { emails_sent: false } } });
    const onSettled = vi.fn();
    const { result } = renderHook(() => useDispatchPayslips("cycle-1", onSettled));

    await act(() => result.current.dispatch());

    expect(post).toHaveBeenCalledWith(API.payroll.dispatchPayslips("cycle-1"));
    expect(onSettled).toHaveBeenCalledTimes(1);
    expect(result.current.dispatchError).toBeNull();
    expect(result.current.isDispatching).toBe(false);
  });

  it("sends one request however often it is clicked while the first is on its way", async () => {
    let finish: (value: unknown) => void = () => {};
    post.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    const onSettled = vi.fn();
    const { result } = renderHook(() => useDispatchPayslips("cycle-1", onSettled));

    await act(async () => {
      const first = result.current.dispatch();
      void result.current.dispatch();
      void result.current.dispatch();
      finish({ data: { success: true } });
      await first;
    });

    expect(post).toHaveBeenCalledTimes(1);
    expect(onSettled).toHaveBeenCalledTimes(1);
  });

  it("shows the server's reason when it refuses, and still reloads so the step shows the saved state", async () => {
    post.mockRejectedValue({ message: "These payslips have already been dispatched.", status: 409 });
    const onSettled = vi.fn();
    const { result } = renderHook(() => useDispatchPayslips("cycle-1", onSettled));

    await act(() => result.current.dispatch());

    expect(result.current.dispatchError).toBe("These payslips have already been dispatched.");
    expect(onSettled).toHaveBeenCalledTimes(1);
    expect(result.current.isDispatching).toBe(false);
  });
});
