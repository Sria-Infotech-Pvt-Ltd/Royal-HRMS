// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import RevokeWaiverModal from "./RevokeWaiverModal";

afterEach(cleanup);

describe("RevokeWaiverModal", () => {
  it("needs a reason of at least 3 characters before the waiver is undone", () => {
    const onConfirm = vi.fn();
    render(<RevokeWaiverModal personName="Asha Rao" requirementLabel="Profile photo" isBusy={false} onConfirm={onConfirm} onClose={vi.fn()} />);
    const confirm = screen.getByRole("button", { name: "Undo waiver" }) as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Reason (kept in the audit log)"), { target: { value: "ab" } });
    expect(confirm.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Reason (kept in the audit log)"), { target: { value: "Camera fixed" } });
    fireEvent.click(confirm);
    expect(onConfirm).toHaveBeenCalledWith("Camera fixed");
  });
});
