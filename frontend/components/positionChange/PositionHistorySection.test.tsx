// @vitest-environment jsdom
// The position area of an employee record: who gets the button, and what the read-only history shows.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { sampleHistoryRow } from "./fixtures";

const server = vi.hoisted(() => ({ history: null as unknown }));
vi.mock("@/hooks/useFetch", () => ({ useFetch: () => ({ data: server.history, loading: false, error: null, refetch: vi.fn() }) }));
vi.mock("./PositionChangeFormModal", () => ({ default: () => <div role="dialog" />, OpenRequestNote: ({ openRequest }: { openRequest: { request_number: string } }) => <p>{openRequest.request_number}</p> }));

import ChangePositionButton from "./ChangePositionButton";
import PositionHistorySection from "./PositionHistorySection";

afterEach(cleanup);
const page = (results: ReturnType<typeof sampleHistoryRow>[]) => ({ count: results.length, page: 1, page_size: 20, total_pages: 1, results });

describe("Position Change History", () => {
  it("shows every recorded detail of a change", () => {
    server.history = page([sampleHistoryRow()]);
    render(<PositionHistorySection employeeCode="10000001" />);
    for (const text of ["Software Engineer", "Senior Engineer", "Delivery", "Platform", "Promotion", "Asha Manager", "Hari Approver", "PCR-2026-0001", "Ready for more responsibility", "Approved", "Approved by", "Approval date"]) {
      expect(screen.getAllByText(text).length, text).toBeGreaterThan(0);
    }
    expect(screen.queryByRole("button")).toBeNull();   // nothing in it can be edited or deleted
  });

  it("does not call a rejection an approval, and says when there is nothing", () => {
    server.history = page([sampleHistoryRow({ final_status: "rejected", final_status_display: "Rejected" })]);
    render(<PositionHistorySection employeeCode="10000001" />);
    expect(screen.queryByText("Approved by")).toBeNull();
    expect(screen.getByText("Decided by")).toBeTruthy();
    cleanup();
    server.history = page([]);
    render(<PositionHistorySection employeeCode="10000001" />);
    expect(screen.getByText("No position changes on record yet.")).toBeTruthy();
  });
});

describe("Change position button", () => {
  const openRequest = { id: "request-9", request_number: "PCR-2026-0009", status: "pending_hr" as const, status_display: "Pending HR Approval", is_scheduled: false, effective_date: "2026-12-28", new_position: "Lead" };

  it("is shown only to somebody the server allows to raise a request, and opens the form", () => {
    const { container, rerender } = render(<ChangePositionButton employeeCode="10000001" state={{ can_raise: false, is_admin_override: false, is_direct: false, open_request: null }} onSaved={vi.fn()} />);
    expect(container.innerHTML).toBe("");
    rerender(<ChangePositionButton employeeCode="10000001" state={{ can_raise: true, is_admin_override: false, is_direct: false, open_request: null }} onSaved={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Change position" }));
    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  it("waits while a request is open and names it", () => {
    render(<ChangePositionButton employeeCode="10000001" state={{ can_raise: true, is_admin_override: false, is_direct: false, open_request: openRequest }} onSaved={vi.fn()} />);
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Change position" }).disabled).toBe(true);
    expect(screen.getByText("PCR-2026-0009")).toBeTruthy();
  });
});
