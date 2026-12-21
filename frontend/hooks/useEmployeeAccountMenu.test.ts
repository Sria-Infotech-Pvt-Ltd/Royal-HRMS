// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, renderHook } from "@testing-library/react";

const granted = new Set<string>();
let currentUserId = "admin-uuid";
vi.mock("@/hooks/usePermission", () => ({ usePermission: (codename: string) => granted.has(codename) }));
vi.mock("@/hooks/useCurrentUser", () => ({ useCurrentUser: () => ({ userId: currentUserId }) }));

import { useEmployeeAccountMenu } from "./useEmployeeAccountMenu";

afterEach(() => { cleanup(); granted.clear(); currentUserId = "admin-uuid"; });

const labels = (result: { current: ReturnType<typeof useEmployeeAccountMenu> }) => result.current.actions.map(action => action.label);

describe("useEmployeeAccountMenu", () => {
  it("offers Disable and Change Password to an account administrator, and Enable once disabled (no Reset Password)", () => {
    granted.add("employees.reset_password").add("employees.edit");
    const enabled = renderHook(() => useEmployeeAccountMenu({ uuid: "emp-uuid", loginDisabled: false, isExited: false }));
    expect(labels(enabled.result)).toEqual(["Disable Employee", "Change Password"]);
    const disabled = renderHook(() => useEmployeeAccountMenu({ uuid: "emp-uuid", loginDisabled: true, isExited: false }));
    expect(labels(disabled.result)).toEqual(["Enable Employee", "Change Password"]);
  });

  it("offers nothing without both permissions, on the administrator's own row, or for someone who has left", () => {
    granted.add("employees.edit");
    expect(labels(renderHook(() => useEmployeeAccountMenu({ uuid: "emp-uuid", isExited: false })).result)).toEqual([]);
    granted.add("employees.reset_password");
    expect(labels(renderHook(() => useEmployeeAccountMenu({ uuid: "admin-uuid", isExited: false })).result)).toEqual([]);
    expect(labels(renderHook(() => useEmployeeAccountMenu({ uuid: "emp-uuid", isExited: true })).result)).toEqual([]);
  });

  it("opens the matching dialog", () => {
    granted.add("employees.reset_password").add("employees.edit");
    const { result } = renderHook(() => useEmployeeAccountMenu({ uuid: "emp-uuid", isExited: false }));
    act(() => result.current.actions[1].onClick());
    expect(result.current.dialog).toBe("change");
    act(() => result.current.closeDialog());
    expect(result.current.dialog).toBeNull();
  });
});
