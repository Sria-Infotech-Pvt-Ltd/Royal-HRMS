// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApprovalModal } from "./ApprovalModal";

function template(name: string, displayName: string, body: string, vars: string[]) {
  return { id: 1, name, display_name: displayName, subject: `${displayName} subject`, body, available_variables: vars, is_active: true };
}

// The approved email comes first on purpose: rejecting must still pick the rejection email.
const TEMPLATES = {
  hrms: [
    template("expense_approved", "Expense Claim Approved", "<p>Approved {title}</p>", ["title"]),
    template("expense_rejected", "Expense Claim Rejected", "<p>{title} rejected. Remarks: {remarks}</p>", ["title", "remarks"]),
    template("leave_rejected", "Leave Request Rejected", "<p>Leave rejected: {remarks}</p>", ["remarks"]),
  ],
};

vi.mock("@/components/Modal", () => ({
  default: ({ title, children, footer }: { title: string; children: React.ReactNode; footer: React.ReactNode }) => (
    <div role="dialog" aria-label={title}>{children}{footer}</div>
  ),
}));
vi.mock("@/hooks/useFetch", () => ({
  useFetch: (url: string | null) => ({
    data: url === "/settings/email-templates/" ? { results: TEMPLATES } : url === "/settings/company/" ? { company_name: "Example Co" } : null,
    loading: false, error: null, status: null, refetch: () => undefined,
  }),
}));
vi.mock("@/lib/clientApi", () => ({
  default: { post: () => Promise.resolve({ data: { data: { context: { title: "Taxi to client" } } } }) },
}));
vi.mock("@/hooks/useCurrentUser", () => ({ useCurrentUser: () => ({ name: "Approver", designation: "HR" }) }));

afterEach(() => cleanup());

function mount(props: Partial<React.ComponentProps<typeof ApprovalModal>> = {}) {
  const onConfirm = vi.fn();
  render(
    <ApprovalModal
      action="reject" kind="expense" entityId={501} itemLabel="Expense" employeeName="Test Employee"
      onConfirm={onConfirm} onClose={() => undefined} saving={false} {...props}
    />,
  );
  return { onConfirm };
}

const preview = () => screen.getByTitle("Email preview").getAttribute("srcdoc") ?? "";
const typeReason = (text: string) => fireEvent.change(screen.getByLabelText(/Remarks/), { target: { value: text } });

describe("ApprovalModal: rejecting an expense offers the rejection email", () => {
  it("opens with the rejection template, fills the typed reason into the preview and sends both", async () => {
    const { onConfirm } = mount();
    expect((screen.getByLabelText("Notification Email Template") as HTMLSelectElement).value).toBe("expense_rejected");
    typeReason("Receipt <missing>");
    await waitFor(() => expect(preview()).toContain("Taxi to client rejected."));
    expect(preview()).toContain("Remarks: Receipt &lt;missing&gt;");
    fireEvent.click(screen.getByRole("button", { name: "Reject & Send Email" }));
    expect(onConfirm).toHaveBeenCalledWith(
      "Receipt <missing>", "expense_rejected", expect.objectContaining({ title: "Taxi to client", remarks: "Receipt &lt;missing&gt;" }),
    );
  });

  it("still requires a reason", async () => {
    const { onConfirm } = mount();
    // Until the server's values for the record arrive, {title} is unfilled and the button stays disabled.
    await waitFor(() => expect(preview()).toContain("Taxi to client"));
    fireEvent.click(screen.getByRole("button", { name: "Reject & Send Email" }));
    expect(screen.getByText("A reason is required to reject.")).toBeTruthy();
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it("can reject without an email", () => {
    const { onConfirm } = mount();
    fireEvent.change(screen.getByLabelText("Notification Email Template"), { target: { value: "" } });
    typeReason("Duplicate claim");
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    expect(onConfirm).toHaveBeenCalledWith("Duplicate claim", undefined, expect.any(Object));
  });
});

describe("ApprovalModal: the other decisions are unchanged", () => {
  it("a leave rejection keeps the short dialog (the server emails it with the reason)", () => {
    const { onConfirm } = mount({ kind: "leave" });
    expect(screen.queryByLabelText("Notification Email Template")).toBeNull();
    typeReason("No cover that week");
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    expect(onConfirm).toHaveBeenCalledWith("No cover that week");
  });

  it("approving an expense defaults to the approval email", () => {
    mount({ action: "approve" });
    expect((screen.getByLabelText("Notification Email Template") as HTMLSelectElement).value).toBe("expense_approved");
    expect(screen.getByRole("button", { name: "Approve & Send Email" })).toBeTruthy();
  });
});
