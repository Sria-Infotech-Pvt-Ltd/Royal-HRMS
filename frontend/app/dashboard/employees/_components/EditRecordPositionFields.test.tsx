// @vitest-environment jsdom
// Position and Org unit in "Edit full record": whoever may change them searches the vacant positions, everybody else only reads them.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SAMPLE_OPTIONS } from "@/components/positionChange/fixtures";
import type { PositionChangeState, PositionPick } from "@/types/positionChange";

const server = vi.hoisted(() => ({ state: null as unknown, asked: [] as (string | null)[] }));
vi.mock("@/hooks/usePositionChangeState", () => ({ usePositionChangeState: () => ({ data: server.state, refetchQuietly: vi.fn() }) }));
vi.mock("@/hooks/useFetch", () => ({ useFetch: (url: string | null) => { server.asked.push(url); return { data: url ? SAMPLE_OPTIONS : null, loading: false, error: null, refetch: vi.fn() }; } }));
vi.mock("@/components/positionChange/PositionChangeFormModal", () => ({
  default: ({ pick, onSaved }: { pick: PositionPick; onSaved: () => void }) => <button type="button" onClick={onSaved}>{`form:${pick.new_position}/${pick.new_org_unit}`}</button>,
  OpenRequestNote: () => <p>a request is open</p>,
}));

import EditRecordPositionFields from "./EditRecordPositionFields";

const DIRECT = "You may change the position directly. No approval is needed, and the change is recorded.";
function mount(over: Partial<PositionChangeState>, title = "Software Engineer") {
  server.asked = [];
  server.state = { can_raise: false, is_admin_override: false, is_direct: false, open_request: null, ...over };
  const onChanged = vi.fn();
  render(<EditRecordPositionFields employeeCode="10000001" positionTitle={title} unitName="Delivery" onChanged={onChanged} />);
  return onChanged;
}
const search = (placeholder: string, text: string) => fireEvent.change(screen.getByPlaceholderText(placeholder), { target: { value: text } });
afterEach(cleanup);

describe("Position and Org unit in Edit full record", () => {
  it("finds a vacant position by typing and opens the change form with it", () => {
    const onChanged = mount({ can_raise: true, is_direct: true });
    expect(screen.getByText(DIRECT)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Software Engineer" }));
    search("Search vacant positions…", "support");
    expect(screen.queryByText(/^Senior Engineer/)).toBeNull();
    fireEvent.click(screen.getByText(/^Team Lead/));
    fireEvent.click(screen.getByRole("button", { name: "form:seat-2/unit-2" }));
    expect(onChanged).toHaveBeenCalledTimes(1);
  });

  it("starts from the org unit just as well: the position is then chosen in the form", () => {
    mount({ can_raise: true, is_direct: true });
    fireEvent.click(screen.getByRole("button", { name: "Delivery" }));
    search("Search org units…", "plat");
    fireEvent.click(screen.getByText("Platform"));
    expect(screen.getByRole("button", { name: "form:/unit-1" })).toBeTruthy();
  });

  it("offers a first position to somebody who has none", () => {
    mount({ can_raise: true, is_direct: true }, "");
    expect(screen.getByRole("button", { name: "Not assigned" })).toBeTruthy();
  });

  it("tells a reporting manager that HR approves it", () => {
    mount({ can_raise: true });
    expect(screen.getByText(/takes effect when HR approves it/)).toBeTruthy();
  });

  it("is read-only for everybody else, and asks for no list of positions", () => {
    mount({});
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText("read-only")).toBeTruthy();
    for (const label of ["Position", "Org unit"]) expect(screen.getByLabelText<HTMLInputElement>(label).readOnly).toBe(true);
    expect(server.asked.every(url => url === null)).toBe(true);
  });

  it("waits while another change is on its way", () => {
    mount({ can_raise: true, is_direct: true, open_request: { id: "r-1", request_number: "PCR-1", status: "pending_hr", status_display: "", is_scheduled: false, effective_date: "2026-12-31", new_position: "Lead" } });
    expect(screen.getByText("a request is open")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });
});
