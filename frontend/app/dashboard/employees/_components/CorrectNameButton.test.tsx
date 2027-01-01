// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const post = vi.hoisted(() => vi.fn());
const held = vi.hoisted(() => ({ permissions: [] as string[] }));
const showToast = vi.hoisted(() => vi.fn());
vi.mock("@/lib/clientApi", () => ({ default: { post } }));
vi.mock("@/hooks/usePermission", () => ({ usePermission: (codename: string) => held.permissions.includes(codename) }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast }) }));

import { API } from "@/lib/api/endpoints";
import CorrectNameButton from "./CorrectNameButton";

const onCorrected = vi.fn();
const mount = () => render(<CorrectNameButton employeeCode="9000001" name={{ first_name: "Asha", middle_name: "", last_name: "Rao" }} onCorrected={onCorrected} />);
const open = () => fireEvent.click(screen.getByRole("button", { name: "Correct name" }));
const save = () => fireEvent.click(screen.getAllByRole("button", { name: "Correct name" }).at(-1)!);

beforeEach(() => { for (const call of [post, showToast, onCorrected]) call.mockReset(); held.permissions = ["employees.edit", "employees.approve"]; });
afterEach(cleanup);

describe("Correct name", () => {
  it("is offered to an administrator and to HR who also approves, not to somebody who may only edit", () => {
    held.permissions = ["employees.edit"];
    mount();
    expect(screen.queryByRole("button")).toBeNull();
    cleanup();
    held.permissions = ["settings.edit"];
    mount();
    expect(screen.getByRole("button", { name: "Correct name" })).toBeTruthy();
  });

  it("needs a reason and sends nothing without one", () => {
    mount();
    open();
    save();
    expect(screen.getByText("Enter the reason for this change.")).toBeTruthy();
    expect(post).not.toHaveBeenCalled();
  });

  it("sends the corrected name with the reason and closes", async () => {
    post.mockResolvedValue({ data: {} });
    mount();
    open();
    fireEvent.change(screen.getByLabelText(/Last name/), { target: { value: "Sharma" } });
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: "Spelling as on the passport" } });
    save();
    await waitFor(() => expect(onCorrected).toHaveBeenCalledTimes(1));
    expect(post).toHaveBeenCalledWith(API.employees.nameCorrection("9000001"), { first_name: "Asha", middle_name: "", last_name: "Sharma", reason: "Spelling as on the passport" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("stays open with the server's reason when it refuses", async () => {
    const answer = { success: false, message: "Enter at least 5 characters.", data: { reason: ["Enter at least 5 characters."] } };
    post.mockRejectedValue({ message: answer.message, status: 400, data: answer, response: { status: 400, data: answer } });
    mount();
    open();
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: "typo" } });
    save();
    expect(await screen.findByText("Enter at least 5 characters.")).toBeTruthy();
    expect(onCorrected).not.toHaveBeenCalled();
  });
});
