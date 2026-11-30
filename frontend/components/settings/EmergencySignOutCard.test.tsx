// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

const canEdit = vi.fn(() => true);
const signOutEveryone = vi.fn();
vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string, params?: Record<string, string | number>) => text.replace(/\{(\w+)\}/g, (_, key: string) => String(params?.[key] ?? "")) }));
vi.mock("@/hooks/usePermission", () => ({ usePermission: () => canEdit() }));
vi.mock("@/hooks/useSignOutEveryone", () => ({
  SIGN_OUT_EVERYONE_CONFIRMATION: "SIGN OUT EVERYONE",
  useSignOutEveryone: () => ({ isWorking: false, result: null, problem: "", signOutEveryone }),
}));

import EmergencySignOutCard from "./EmergencySignOutCard";

describe("EmergencySignOutCard", () => {
  beforeEach(() => { canEdit.mockReturnValue(true); signOutEveryone.mockReset(); });

  it("is hidden from people who cannot edit settings", () => {
    canEdit.mockReturnValue(false);
    const { container } = render(<EmergencySignOutCard />);
    expect(container.innerHTML).toBe("");
  });

  it("only signs everyone out after a reason and the typed words", () => {
    render(<EmergencySignOutCard />);
    fireEvent.click(screen.getByRole("button", { name: "Sign out everyone" }));
    const submit = screen.getByRole("button", { name: "Sign out everyone now" });
    expect(submit instanceof HTMLButtonElement && submit.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Reason (kept in the audit log)"), { target: { value: "Leaked passwords" } });
    fireEvent.change(screen.getByLabelText("Type SIGN OUT EVERYONE to confirm"), { target: { value: "sign out" } });
    expect(submit instanceof HTMLButtonElement && submit.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Type SIGN OUT EVERYONE to confirm"), { target: { value: "sign out everyone" } });
    fireEvent.click(submit);
    expect(signOutEveryone).toHaveBeenCalledWith("sign out everyone", "Leaked passwords");
  });
});
