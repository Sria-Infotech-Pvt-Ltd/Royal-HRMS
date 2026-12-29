// @vitest-environment jsdom
// Reviewing a request: only the steps the server allows are offered, each one is confirmed first, and a refusal stays on screen.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { API } from "@/lib/api/endpoints";
import { sampleRequest } from "./fixtures";
import type { PositionChangeDetail } from "@/types/positionChange";

const server = vi.hoisted(() => ({ request: null as unknown, post: vi.fn(), remove: vi.fn(), showToast: vi.fn(), refetchQuietly: vi.fn() }));
vi.mock("@/hooks/useFetch", () => ({ useFetch: () => ({ data: server.request, loading: false, error: null, refetchQuietly: server.refetchQuietly }) }));
vi.mock("@/lib/clientApi", () => ({ default: { post: server.post, delete: server.remove } }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast: server.showToast }) }));

import PositionChangeDetailModal from "./PositionChangeDetailModal";
import { stepWording } from "./PositionChangeStepDialog";

function mount(over: Partial<PositionChangeDetail>) {
  server.request = sampleRequest(over);
  const handlers = { onClose: vi.fn(), onChanged: vi.fn(), onEdit: vi.fn() };
  render(<PositionChangeDetailModal requestId="request-1" {...handlers} />);
  return handlers;
}
const button = (name: string | RegExp) => screen.queryByRole("button", { name });
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
/** The confirmation, found by its question. */
const dialog = (title: string) => within(screen.getByText(title).closest('[role="dialog"]') as HTMLElement);   // Modal always has this wrapper

beforeEach(() => { server.post.mockReset().mockResolvedValue({ data: {} }); server.remove.mockReset().mockResolvedValue({ data: {} }); server.showToast.mockReset(); server.refetchQuietly.mockReset(); });
afterEach(cleanup);

describe("Position change request", () => {
  it("offers no step to somebody who may only read it", () => {
    mount({});
    for (const name of [/Approve/, /^Reject$/, "Cancel Request", "Discard Draft"]) expect(button(name)).toBeNull();
  });

  it("approves only after the confirmation, and refreshes the list behind", async () => {
    const { onChanged } = mount({ can_decide: true });
    press(/Approve/);
    expect(server.post).not.toHaveBeenCalled();
    fireEvent.click(dialog("Approve this position change?").getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(server.showToast).toHaveBeenCalledWith("Request approved.", "success"));
    expect(server.post).toHaveBeenCalledWith(API.positionChanges.approve("request-1"), { note: "" });
    expect(onChanged).toHaveBeenCalled();
  });

  it("needs a reason to reject", async () => {
    mount({ can_decide: true });
    press(/^\s*Reject$/);
    const question = dialog("Reject this position change?");
    fireEvent.click(question.getByRole("button", { name: "Reject Request" }));
    expect(question.getByText("Enter the reason for rejecting this request.")).toBeTruthy();
    expect(server.post).not.toHaveBeenCalled();
    fireEvent.change(question.getByRole("textbox"), { target: { value: " Not this quarter " } });
    fireEvent.click(question.getByRole("button", { name: "Reject Request" }));
    await waitFor(() => expect(server.post).toHaveBeenCalledWith(API.positionChanges.reject("request-1"), { reason: "Not this quarter" }));
  });

  it("keeps the dialog open with the server's reason when somebody else decided first", async () => {
    server.post.mockRejectedValue({ response: { status: 409, data: { success: false, message: "This request has already been approved.", data: null } } });
    const { onChanged } = mount({ can_decide: true });
    press(/Approve/);
    fireEvent.click(dialog("Approve this position change?").getByRole("button", { name: "Approve" }));
    expect(await screen.findByText("This request has already been approved.")).toBeTruthy();
    expect(server.showToast).not.toHaveBeenCalled();
    expect(onChanged).toHaveBeenCalled();
    expect(server.refetchQuietly).toHaveBeenCalled();
  });

  it("lets the raiser continue or discard a draft", async () => {
    const { onEdit, onClose } = mount({ status: "draft", request_number: null, can_edit: true });
    press("Continue Editing");
    expect(onEdit).toHaveBeenCalled();
    press("Discard Draft");
    fireEvent.click(dialog("Discard this draft?").getByRole("button", { name: "Discard Draft" }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(server.remove).toHaveBeenCalledWith(API.positionChanges.detail("request-1"));
  });

  it("says when the position changes, and asks for a reason to call off an approved change", () => {
    const later = sampleRequest({ effective_date: "2027-01-15" });
    expect(stepWording("approve", later, "2026-12-28").body).toContain("automatically on {date}");
    expect(stepWording("approve", sampleRequest(), "2026-12-28").body).toContain("changes now");
    expect(stepWording("cancel", sampleRequest({ is_scheduled: true }), "2026-12-28").requiredMessage).not.toBeNull();
    expect(stepWording("cancel", sampleRequest(), "2026-12-28").requiredMessage).toBeNull();
  });
});
