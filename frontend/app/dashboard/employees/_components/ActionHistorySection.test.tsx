// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const post = vi.hoisted(() => vi.fn());
const showToast = vi.hoisted(() => vi.fn());
vi.mock("@/lib/clientApi", () => ({ default: { post } }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast }) }));

import { API } from "@/lib/api/endpoints";
import ActionHistorySection, { type ActionHistoryRow } from "./ActionHistorySection";

const row = (over: Partial<ActionHistoryRow> = {}): ActionHistoryRow => ({
  action_type: "Employment type change", reason_display: "New or changed contract", position_title: "", org_unit_name: "", status_display: "Scheduled",
  effective_from: "2027-02-01", effective_to: "9999-12-31", is_current: false, ...over,
});
const onCancelled = vi.fn();
const mount = (rows: ActionHistoryRow[]) => render(<ActionHistorySection employeeCode="9000001" rows={rows} openRequests={[]} onCancelled={onCancelled} />);

beforeEach(() => { for (const call of [post, showToast, onCancelled]) call.mockReset(); });
afterEach(cleanup);

describe("a change that waits for its date", () => {
  it("can be called off after a question, and the history is read again", async () => {
    post.mockResolvedValue({ data: {} });
    mount([row({ scheduled_change_id: "change-1", can_cancel: true })]);
    fireEvent.click(screen.getByRole("button", { name: "Cancel this change" }));
    expect(post).not.toHaveBeenCalled();
    expect(screen.getByText(/planned for 01-02-2027/)).toBeTruthy();
    fireEvent.click(screen.getAllByRole("button", { name: "Cancel this change" }).at(-1)!);
    await waitFor(() => expect(onCancelled).toHaveBeenCalledTimes(1));
    expect(post).toHaveBeenCalledWith(API.employees.employmentChangeCancel("9000001", "change-1"));
  });

  it("offers no button to somebody who may not cancel it, nor on what already happened", () => {
    mount([row({ scheduled_change_id: "change-1", can_cancel: false }), row({ is_current: true })]);
    expect(screen.queryByRole("button", { name: "Cancel this change" })).toBeNull();
  });

  it("says why when the server refuses", async () => {
    post.mockRejectedValue({ response: { data: { message: "It has taken effect already." } } });
    mount([row({ scheduled_change_id: "change-1", can_cancel: true })]);
    fireEvent.click(screen.getByRole("button", { name: "Cancel this change" }));
    fireEvent.click(screen.getAllByRole("button", { name: "Cancel this change" }).at(-1)!);
    await waitFor(() => expect(showToast).toHaveBeenCalledWith("It has taken effect already.", "error"));
    expect(onCancelled).not.toHaveBeenCalled();
  });
});
