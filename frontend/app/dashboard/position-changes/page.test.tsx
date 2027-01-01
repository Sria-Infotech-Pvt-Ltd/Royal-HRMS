// @vitest-environment jsdom
// /dashboard/position-changes: old links lead into the Inbox; somebody without an Inbox keeps the page.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const held = vi.hoisted(() => ({ user: null as { is_superuser: boolean; permissions: string[] } | null }));
const replace = vi.hoisted(() => vi.fn());
const router = vi.hoisted(() => ({ replace }));
vi.mock("next/navigation", () => ({ useRouter: () => router, useSearchParams: () => new URLSearchParams() }));
vi.mock("@/hooks/useCurrentUser", () => ({ useCurrentUser: () => held.user }));
vi.mock("./_components/PositionChangeWorkspace", () => ({ default: () => <div>requests</div> }));

import PositionChangesPage from "./page";

beforeEach(() => { replace.mockReset(); window.history.replaceState(null, "", "/dashboard/position-changes?request=abc"); });
afterEach(cleanup);

describe("position changes page", () => {
  it.each([
    ["a manager who also approves leave", { is_superuser: false, permissions: ["employees.view", "leave.approve"] }],
    ["a superuser", { is_superuser: true, permissions: [] }],
  ])("takes %s to the Inbox with the same request open", (_who, user) => {
    held.user = user;
    render(<PositionChangesPage />);
    expect(replace).toHaveBeenCalledWith("/dashboard/approvals?request=abc&section=position_changes");
    expect(screen.queryByText("requests")).toBeNull();
  });

  it("stays the page of somebody who has no Inbox", () => {
    held.user = { is_superuser: false, permissions: ["employees.view"] };
    render(<PositionChangesPage />);
    expect(screen.getByText("requests")).toBeTruthy();
    expect(replace).not.toHaveBeenCalled();
  });
});
