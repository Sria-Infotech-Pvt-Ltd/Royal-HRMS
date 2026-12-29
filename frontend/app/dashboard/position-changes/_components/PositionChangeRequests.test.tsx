// @vitest-environment jsdom
// The approvals list: every column of a request, the filters and the order reach the server, and opening a row.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { sampleRequest } from "@/components/positionChange/fixtures";
import type { PositionChangePage } from "@/types/positionChange";

const server = vi.hoisted(() => ({ page: null as unknown, urls: [] as string[] }));
// Only the requests are answered here; "My team" above them has its own tests (PositionChangeTeamPanel.test.tsx).
vi.mock("@/hooks/useFetch", () => ({
  useFetch: (url: string | null) => {
    const isRequests = url !== null && !url.includes("/team/");
    if (isRequests) server.urls.push(url);
    return { data: isRequests ? server.page : null, loading: false, error: null, refetch: vi.fn(), refetchQuietly: vi.fn() };
  },
}));
vi.mock("@/hooks/useDebouncedValue", () => ({ useDebouncedValue: (value: string) => value }));
vi.mock("@/components/positionChange/PositionChangeDetailModal", () => ({ default: ({ requestId }: { requestId: string }) => <div role="dialog">{requestId}</div> }));
vi.mock("@/components/positionChange/PositionChangeFormModal", () => ({ default: () => null }));

import PositionChangeRequests from "./PositionChangeRequests";

const page = (over: Partial<PositionChangePage> = {}): PositionChangePage => ({
  count: 1, page: 1, page_size: 20, total_pages: 1, results: [sampleRequest()], departments: ["Delivery", "Platform"],
  status_counts: { draft: 0, pending_hr: 1, approved: 4, rejected: 2, cancelled: 0 }, ...over,
});
const lastQuery = () => new URLSearchParams(server.urls.at(-1)?.split("?")[1]);

beforeEach(() => { server.page = page(); server.urls = []; });
afterEach(cleanup);

describe("Position Change Approvals list", () => {
  it("shows every detail of a request in its row and opens it", () => {
    const onOpenRequest = vi.fn();
    render(<PositionChangeRequests scope="approvals" openRequestId={null} onOpenRequest={onOpenRequest} />);
    const row = within(screen.getAllByRole("row")[1]);
    for (const text of ["PCR-2026-0001", "Esha Employee", "10000001", "Software Engineer", "Senior Engineer", "Promotion", "Asha Manager", "Pending HR Approval"]) {
      expect(row.getByText(text), text).toBeTruthy();
    }
    fireEvent.click(row.getByRole("button", { name: "View request of Esha Employee" }));
    expect(onOpenRequest).toHaveBeenCalledWith("request-1");
  });

  it("sends the chosen filters and starts with the newest request", () => {
    render(<PositionChangeRequests scope="approvals" openRequestId={null} onOpenRequest={vi.fn()} />);
    expect(Object.fromEntries(lastQuery())).toMatchObject({ scope: "approvals", sort: "-submitted_at", page: "1" });
    fireEvent.click(screen.getByRole("button", { name: "Rejected (2)" }));
    expect(lastQuery().get("status")).toBe("rejected");
    fireEvent.change(screen.getByLabelText("Department"), { target: { value: "Platform" } });
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "esha" } });
    expect(Object.fromEntries(lastQuery())).toMatchObject({ status: "rejected", department: "Platform", search: "esha" });
    fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(lastQuery().has("status")).toBe(false);
  });

  it("sorts by a column heading and says so", () => {
    render(<PositionChangeRequests scope="approvals" openRequestId={null} onOpenRequest={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Effective date" }));
    expect(lastQuery().get("sort")).toBe("-effective_date");
    expect(screen.getByRole("columnheader", { name: "Effective date" }).getAttribute("aria-sort")).toBe("descending");
  });

  it("offers drafts only to the person who writes them", () => {
    const { unmount } = render(<PositionChangeRequests scope="approvals" openRequestId={null} onOpenRequest={vi.fn()} />);
    expect(screen.queryByRole("button", { name: /^Draft/ })).toBeNull();
    unmount();
    render(<PositionChangeRequests scope="mine" openRequestId={null} onOpenRequest={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Draft (0)" })).toBeTruthy();
  });

  it("explains an empty list and opens the request named in the address", () => {
    server.page = page({ count: 0, results: [] });
    render(<PositionChangeRequests scope="mine" openRequestId="request-7" onOpenRequest={vi.fn()} />);
    expect(screen.getByText(/You have not requested a position change yet/)).toBeTruthy();
    expect(screen.getByRole("dialog").textContent).toBe("request-7");
  });
});
