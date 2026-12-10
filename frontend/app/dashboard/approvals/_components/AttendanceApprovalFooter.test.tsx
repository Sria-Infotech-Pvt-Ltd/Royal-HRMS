// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import AttendanceApprovalFooter from "./AttendanceApprovalFooter";

afterEach(() => cleanup());

function mount(props: Partial<React.ComponentProps<typeof AttendanceApprovalFooter>> = {}) {
  const onApprove = vi.fn();
  render(
    <AttendanceApprovalFooter
      mode="onBehalf" pendingManagers={2} isReasonRequired comment="" onCommentChange={vi.fn()} isSelfApproved={false}
      onSelfApprovedChange={vi.fn()} isApproving={false} onApprove={onApprove} {...props}
    />,
  );
  return { onApprove };
}

describe("AttendanceApprovalFooter: a super admin approving L1 on the managers' behalf", () => {
  it("says how many managers it covers and offers no self-attestation", () => {
    mount();
    expect(screen.getByText("Super admin: approve L1 on behalf of the 2 manager(s) who have not signed off yet")).toBeTruthy();
    expect(screen.getByText("Each manager is told, and your reason is kept in the audit log.")).toBeTruthy();
    expect(screen.queryByRole("checkbox")).toBeNull();
  });

  it("cannot be sent without a reason", () => {
    const { onApprove } = mount({ comment: "   " });
    const button = screen.getByRole("button", { name: "Approve L1 on the managers' behalf" }) as HTMLButtonElement; // getByRole("button") is always a button
    expect(button.disabled).toBe(true);
    fireEvent.click(button);
    expect(onApprove).not.toHaveBeenCalled();
  });

  it("is sent once a reason is given", () => {
    const { onApprove } = mount({ comment: "Managers on leave this week" });
    fireEvent.click(screen.getByRole("button", { name: "Approve L1 on the managers' behalf" }));
    expect(onApprove).toHaveBeenCalledTimes(1);
  });

  it("leaves a manager's own sign-off as it was: optional note, no star, and the self-attestation tick", () => {
    const { onApprove } = mount({ mode: "own", isReasonRequired: false });
    expect(screen.getByRole("checkbox")).toBeTruthy();
    expect(screen.queryByText("*")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Approve L1 Attendance" }));
    expect(onApprove).toHaveBeenCalledTimes(1);
  });
});

describe("AttendanceApprovalFooter: a super admin's L2 approval needs a reason", () => {
  it("marks the reason with a star and holds the button until it is filled", () => {
    const { onApprove } = mount({ mode: "l2", comment: "" });
    expect(screen.getByLabelText(/Reason/).getAttribute("placeholder")).toBe("Reason for your approval (required)…");
    expect(screen.getByText("*")).toBeTruthy();
    const button = screen.getByRole("button", { name: "Approve L2 Attendance" }) as HTMLButtonElement; // getByRole("button") is always a button
    expect(button.disabled).toBe(true);
    fireEvent.click(button);
    expect(onApprove).not.toHaveBeenCalled();
  });

  it("is sent once a reason is given", () => {
    const { onApprove } = mount({ mode: "l2", comment: "Checked the branch register" });
    fireEvent.click(screen.getByRole("button", { name: "Approve L2 Attendance" }));
    expect(onApprove).toHaveBeenCalledTimes(1);
  });

  it("stays optional for HR", () => {
    const { onApprove } = mount({ mode: "l2", isReasonRequired: false });
    expect(screen.queryByText("*")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Approve L2 Attendance" }));
    expect(onApprove).toHaveBeenCalledTimes(1);
  });
});
