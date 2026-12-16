// @vitest-environment jsdom
// HR review drawer: sending an application back for corrections needs remarks
// (the employee is shown them). Approve is unaffected.
import { act, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

vi.mock("@/lib/clientApi", () => ({ default: { get: vi.fn(() => Promise.resolve({ data: { data: [] } })) } }));
vi.mock("@/components/DocPreviewModal", () => ({ default: () => null }));
vi.mock("@/components/Modal", () => ({
  default: ({ children, footer }: { children: React.ReactNode; footer?: React.ReactNode }) => <div>{children}{footer}</div>,
}));

import OnboardingDrawer, { type ApprovalUser } from "./OnboardingDrawer";

const USER: ApprovalUser = {
  id: "u1", full_name: "New Hire", email: "new.hire@test.com", phone: "", department: "", designation: "",
  branch: "", role_name: "", role_display: "", employee_id: "", onboarding_status: "submitted",
  date_joined: "", profile: null, documents: [],
};

let el: HTMLDivElement, root: Root;
const onAction = vi.fn();

function Harness({ user = USER }: { user?: ApprovalUser }) {
  const [remarks, setRemarks] = useState("");
  return (
    <OnboardingDrawer user={user} remarks={remarks} acting={false} actionErr={null}
      onRemarksChange={setRemarks} onAction={onAction} onClose={() => {}} />
  );
}

async function mount(user: ApprovalUser = USER) {
  el = document.createElement("div");
  document.body.appendChild(el);
  root = createRoot(el);
  await act(async () => { root.render(<Harness user={user} />); });
}
afterEach(() => { act(() => root.unmount()); el.remove(); onAction.mockReset(); });

const sendBack = () => Array.from(el.querySelectorAll("button")).find(b => b.textContent?.includes("Send Back for Corrections"))!;
function type(value: string) {
  const ta = el.querySelector("#onboarding-remarks") as HTMLTextAreaElement;
  const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!;
  act(() => { setter.call(ta, value); ta.dispatchEvent(new Event("input", { bubbles: true })); });
}

describe("Send Back for Corrections", () => {
  it("is refused without remarks, with a message", async () => {
    await mount();
    await act(async () => { sendBack().click(); });
    expect(onAction).not.toHaveBeenCalled();
    expect(el.querySelector('[data-testid="remarks-error"]')?.textContent).toContain("Enter remarks");
  });

  it("whitespace-only remarks count as none", async () => {
    await mount();
    type("   ");
    await act(async () => { sendBack().click(); });
    expect(onAction).not.toHaveBeenCalled();
  });

  it("sends back once remarks are entered, and clears the message", async () => {
    await mount();
    await act(async () => { sendBack().click(); });
    type("Please upload a clear PAN card document.");
    expect(el.querySelector('[data-testid="remarks-error"]')).toBeNull();
    await act(async () => { sendBack().click(); });
    expect(onAction).toHaveBeenCalledWith("u1", "reject");
  });
});

describe("Nominee Details in the review", () => {
  const nominee = {
    id: 1, full_name: "Asha Rao", relationship: "spouse", date_of_birth: "1990-04-02", gender: "female",
    phone: "", address: "", nomination_type: "pf", nomination_type_other: "", percentage: "60.50",
    guardian_name: "", guardian_relationship: "", guardian_phone: "",
  };

  it("lists the candidate's nominees", async () => {
    await mount({ ...USER, nominees: [nominee] });
    const list = el.querySelector('[data-testid="nominee-list"]')?.textContent ?? "";
    expect(el.textContent).toContain("Nominee Details (1)");
    expect(list).toContain("Asha Rao");
    expect(list).toContain("Spouse");
    expect(list).toContain("PF · 60.5%");
  });

  it("says when none were added", async () => {
    await mount({ ...USER, nominees: [] });
    expect(el.textContent).toContain("No nominees added.");
  });
});
