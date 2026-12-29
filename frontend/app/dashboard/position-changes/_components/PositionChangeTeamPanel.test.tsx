// @vitest-environment jsdom
// "My team" on the Position Changes page: a reporting manager sees their people and starts, resumes or follows a request from there.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EMPLOYEE, sampleRequest } from "@/components/positionChange/fixtures";
import type { OpenPositionChange, PositionChangePage, PositionChangeTeamMember, PositionChangeTeamPage } from "@/types/positionChange";

const server = vi.hoisted(() => ({ team: null as unknown, teamError: null as string | null, requests: null as unknown, urls: [] as string[], refetched: [] as string[] }));
vi.mock("@/hooks/useFetch", () => ({
  useFetch: (url: string | null) => {
    if (url) server.urls.push(url);
    const isTeam = url?.includes("/team/") ?? false;
    const quietly = () => { server.refetched.push(isTeam ? "team" : "requests"); };
    return { data: !url || (isTeam && server.teamError) ? null : isTeam ? server.team : server.requests, loading: false, error: isTeam ? server.teamError : null, refetch: vi.fn(), refetchQuietly: quietly };
  },
}));
vi.mock("@/hooks/useDebouncedValue", () => ({ useDebouncedValue: (value: string) => value }));
vi.mock("@/components/positionChange/PositionChangeDetailModal", () => ({ default: () => null }));
vi.mock("@/components/positionChange/PositionChangeFormModal", () => ({
  default: ({ employeeCode, onSaved }: { employeeCode: string; onSaved: () => void }) => <div role="dialog">{employeeCode}<button type="button" onClick={onSaved}>save</button></div>,
}));

import PositionChangeRequests from "./PositionChangeRequests";

const member = (over: Partial<PositionChangeTeamMember> = {}): PositionChangeTeamMember =>
  ({ ...EMPLOYEE, current_position: "Software Engineer", department: "Delivery", open_request: null, has_draft: false, ...over });
const teamPage = (results: PositionChangeTeamMember[], over: Partial<PositionChangeTeamPage> = {}): PositionChangeTeamPage =>
  ({ count: results.length, page: 1, page_size: 10, total_pages: 1, results, ...over });
const NO_REQUESTS: PositionChangePage = {
  count: 0, page: 1, page_size: 20, total_pages: 1, results: [], departments: [], status_counts: { draft: 0, pending_hr: 0, approved: 0, rejected: 0, cancelled: 0 },
};
const PENDING: OpenPositionChange = {
  id: "request-9", request_number: "PCR-2026-0009", status: "pending_hr", status_display: "Pending HR Approval", is_scheduled: false, effective_date: "2026-12-20", new_position: "Senior Engineer",
};
const show = (scope: "mine" | "approvals" = "mine", onOpenRequest = vi.fn()) => {
  render(<PositionChangeRequests scope={scope} openRequestId={null} onOpenRequest={onOpenRequest} />);
  return onOpenRequest;
};
const team = () => within(screen.getByRole("region", { name: "My team" }));

beforeEach(() => { server.team = teamPage([member()]); server.teamError = null; server.requests = NO_REQUESTS; server.urls = []; server.refetched = []; });
afterEach(cleanup);

describe("My team on the Position Changes page", () => {
  it("lists the manager's people and opens the request form for the chosen one", () => {
    show();
    for (const text of ["Esha Employee", "10000001", "Software Engineer", "Delivery"]) expect(team().getByText(text), text).toBeTruthy();
    fireEvent.click(team().getByRole("button", { name: "Change position: Esha Employee" }));
    expect(screen.getByRole("dialog").textContent).toContain("10000001");
    fireEvent.click(screen.getByRole("button", { name: "save" }));
    expect(server.refetched.sort()).toEqual(["requests", "team"]);
  });

  it("resumes a draft, and opens the request that is already waiting", () => {
    server.team = teamPage([member({ has_draft: true }), member({ id: "person-2", employee_id: "10000005", name: "Ravi Report", open_request: PENDING })]);
    const onOpenRequest = show();
    expect(team().getByRole("button", { name: "Resume draft: Esha Employee" })).toBeTruthy();
    expect(team().getByText("Pending HR Approval")).toBeTruthy();
    expect(team().queryByRole("button", { name: "Change position: Ravi Report" })).toBeNull();
    fireEvent.click(team().getByRole("button", { name: "View request of Ravi Report" }));
    expect(onOpenRequest).toHaveBeenCalledWith("request-9");
  });

  it("offers a search only for a long team and sends it to the server", () => {
    show();
    expect(team().queryByRole("searchbox")).toBeNull();
    cleanup();
    server.team = teamPage([member()], { count: 24, total_pages: 3 });
    show();
    fireEvent.change(team().getByRole("searchbox"), { target: { value: " ravi " } });
    const last = server.urls.filter(url => url.includes("/team/")).at(-1);
    expect(Object.fromEntries(new URLSearchParams(last?.split("?")[1]))).toEqual({ page: "1", page_size: "10", search: "ravi" });
  });

  it("says why the list is empty, and shows a failure instead of an empty list", () => {
    server.team = teamPage([]);
    show();
    expect(team().getByRole("status").textContent).toContain("No employees report to you.");
    cleanup();
    server.teamError = "Could not load.";
    show();
    expect(team().getByRole("alert").textContent).toBe("Could not load.");
  });

  it("is not on the list that HR reviews", () => {
    server.requests = { ...NO_REQUESTS, count: 1, results: [sampleRequest()] };
    show("approvals");
    expect(screen.queryByRole("region", { name: "My team" })).toBeNull();
    expect(server.urls.some(url => url.includes("/team/"))).toBe(false);
  });
});
