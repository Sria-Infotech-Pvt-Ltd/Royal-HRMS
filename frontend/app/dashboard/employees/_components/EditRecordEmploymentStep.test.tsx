// @vitest-environment jsdom
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { API } from "@/lib/api/endpoints";
import { EMPTY_EMPLOYMENT, type EmploymentDraft } from "../../hire/[hireActionId]/_components/EmploymentStep";

// The REAL step + REAL useEmploymentLookups; only the network is replaced.
const get = vi.fn();
vi.mock("@/lib/clientApi", () => ({
  default: { get: (...args: unknown[]) => get(...args) },
  isSessionKnownExpired: () => false,
}));

import EditRecordEmploymentStep from "./EditRecordEmploymentStep";

const BRANCHES = [
  { id: 1, branch_name: "Kondapur", branch_code: "KDP01" },
  { id: 2, branch_name: "Mulugu", branch_code: "MLG01" },
];
const paged = <T,>(results: T[]) => ({ data: { data: { results } } });

type BranchReply = "ok" | "empty" | "fail";
function mockNetwork(branchReply: BranchReply) {
  get.mockImplementation(async (url: string) => {
    if (url === API.employees.branches) {
      if (branchReply === "fail") throw new Error("403");
      return paged(branchReply === "empty" ? [] : BRANCHES);
    }
    return paged([]);
  });
}

// The lookup hook caches for 5 minutes at module level; moving the clock on makes every test fetch afresh.
let clock = Date.now();
beforeEach(() => {
  clock += 10 * 60 * 1000;
  vi.spyOn(Date, "now").mockImplementation(() => clock);
  get.mockReset();
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const draftOf = (over: Partial<EmploymentDraft> = {}): EmploymentDraft => ({
  ...EMPTY_EMPLOYMENT, employment_type: "Full-time", branch: "Kondapur", work_location: "Plot 14, Kondapur",
  work_mode: "office", notice_period_days: "30", ...over,
});

/** Behaves like EditRecordModal: owns the draft, hands it down, and records every draft the step emits. */
function mount(initial: EmploymentDraft) {
  const emitted: EmploymentDraft[] = [];
  function Harness() {
    const [draft, setDraft] = useState(initial);
    return <EditRecordEmploymentStep employeeCode="10000001" onPositionChanged={() => {}} value={draft} onChange={next => { emitted.push(next); setDraft(next); }} positionTitle="Engineer" orgUnitName="Tech" />;
  }
  render(<Harness />);
  return emitted;
}

describe("EditRecordEmploymentStep > Position", () => {
  it("shows the position without any way to edit it, and says how it changes", () => {
    mockNetwork("ok");
    mount(draftOf());
    const position = screen.getByLabelText<HTMLInputElement>("Position");
    expect(position.value).toBe("Engineer");
    expect(position.readOnly).toBe(true);
    expect(screen.getByText(/Changed by an administrator/)).toBeTruthy();
  });
});

describe("EditRecordEmploymentStep > Reporting manager", () => {
  const step = (over: { reportingManagerName?: string; dotted?: string }) => render(
    <EditRecordEmploymentStep employeeCode="10000001" onPositionChanged={() => {}} value={draftOf({ dotted_line_manager_id: over.dotted ?? "" })} onChange={() => {}}
      positionTitle="Engineer" orgUnitName="Tech" reportingManagerName={over.reportingManagerName} currentDottedLineManager={{ uuid: "m-1", name: "Vikram Rao" }} />);

  it("comes from the organisation chart and cannot be edited", async () => {
    mockNetwork("ok");
    step({ reportingManagerName: "Leela Head" });
    const box = screen.getByLabelText<HTMLInputElement>("Reporting manager");
    expect(box.value).toContain("Leela Head");
    expect(box.readOnly).toBe(true);
    await waitFor(() => expect(get).toHaveBeenCalled());
  });

  it("says so when nobody is placed above the position", async () => {
    mockNetwork("ok");
    step({});
    expect(screen.getByRole("status").textContent).toContain("No manager is placed above this position");
    await waitFor(() => expect(get).toHaveBeenCalled());
  });

  it("names the dotted-line manager on record even when the list does not hold them", async () => {
    mockNetwork("ok");
    step({ dotted: "m-1" });
    await waitFor(() => expect(screen.getByRole("button", { name: /Vikram Rao/ })).toBeTruthy());
  });
});

describe("EditRecordEmploymentStep > details with their own action", () => {
  it("shows the employment type and the Company Code read-only and says where they change", async () => {
    mockNetwork("ok");
    mount(draftOf());
    for (const [label, value] of [["Employment type", "Full-time"], ["Company Code", "Kondapur"]]) {
      const box = screen.getByLabelText<HTMLInputElement>(label);
      expect([box.value, box.readOnly]).toEqual([value, true]);
    }
    expect(screen.getAllByText(/Changes with Perform an action/)).toHaveLength(2);
    await waitFor(() => expect(get).toHaveBeenCalled());
  });

  it("keeps the rest of the step usable when a lookup fails", async () => {
    mockNetwork("fail");
    const emitted = mount(draftOf());
    await waitFor(() => expect(get).toHaveBeenCalled());
    fireEvent.change(screen.getByText("Work mode").closest(".f")!.querySelector("select")!, { target: { value: "remote" } });
    expect(emitted.at(-1)).toEqual({ ...draftOf(), work_mode: "remote" });
  });
});

describe("EditRecordEmploymentStep > Notice period", () => {
  it("says which notice applies during probation, and what the company rule gives when none is agreed", async () => {
    mockNetwork("ok");
    render(<EditRecordEmploymentStep employeeCode="10000001" onPositionChanged={() => {}} value={draftOf({ notice_period_days: "" })} onChange={() => {}} positionTitle="Engineer" orgUnitName="Tech" noticeDuringProbation={30} companyNotice={60} />);
    expect(screen.getByText("During probation it is always 30 days.")).toBeTruthy();
    expect(screen.getByRole("option", { name: "Company rule (60 days)" })).toBeTruthy();
    await waitFor(() => expect(get).toHaveBeenCalled());
  });
});
