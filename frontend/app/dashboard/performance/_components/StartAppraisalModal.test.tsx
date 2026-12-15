// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import StartAppraisalModal from "./StartAppraisalModal";
import type { ApiCycle } from "@/types/performanceHub";

const post = vi.fn();
vi.mock("@/lib/clientApi", () => ({ default: { post: (...args: unknown[]) => post(...args), get: vi.fn(async () => ({ data: { data: { results: [] } } })) } }));

const cycle: ApiCycle = { id: "c1", name: "Q4 2026", period_start: "2026-10-01", period_end: "2026-12-31", self_review_due: "2026-12-15", manager_review_due: "2026-12-20", status: "active" };
const preview = {
  cycle_name: "Q4 2026", in_scope: 5, not_joined_yet: 1, already_started: 2, to_create: 3, without_manager_count: 1,
  without_manager: [{ employee_id: "E003", name: "Orphan Person" }], branches: [{ name: "HQ", count: 3 }, { name: "Pune", count: 2 }],
};

beforeEach(() => {
  post.mockReset();
  post.mockImplementation(async (_url: string, body: { dry_run: boolean }) => ({ data: { data: body.dry_run ? preview : { ...preview, created: 3 } } }));
});
afterEach(cleanup);

describe("StartAppraisalModal", () => {
  it("previews what starting would do, warns about people without a manager, then starts", async () => {
    const onStarted = vi.fn();
    render(<StartAppraisalModal cycle={cycle} onClose={() => undefined} onStarted={onStarted} />);
    expect(await screen.findByText("3 appraisals will be opened")).toBeTruthy();
    expect(screen.getByText(/2 already started · 1 not joined yet/)).toBeTruthy();
    expect(screen.getByText(/Orphan Person \(E003\)/)).toBeTruthy();
    expect(post.mock.calls[0][1]).toMatchObject({ mode: "all", dry_run: true });
    fireEvent.click(screen.getByRole("button", { name: "Start appraisals" }));
    expect(await screen.findByText("3 appraisals started.")).toBeTruthy();
    expect(post.mock.calls.at(-1)?.[1]).toMatchObject({ mode: "all", dry_run: false });
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(onStarted).toHaveBeenCalled();
  });

  it("starts by branch only once a branch is ticked", async () => {
    render(<StartAppraisalModal cycle={cycle} onClose={() => undefined} onStarted={() => undefined} />);
    await screen.findByText("3 appraisals will be opened");
    fireEvent.click(screen.getByRole("radio", { name: /By branch/ }));
    expect(screen.queryByText("3 appraisals will be opened")).toBeNull();
    fireEvent.click(await screen.findByLabelText(/Pune/));
    await waitFor(() => expect(post.mock.calls.at(-1)?.[1]).toMatchObject({ mode: "branch", branches: ["Pune"], dry_run: true }));
  });

  it("cannot start when nothing would be created, and shows a refusal", async () => {
    post.mockImplementation(async () => ({ data: { data: { ...preview, to_create: 0 } } }));
    render(<StartAppraisalModal cycle={cycle} onClose={() => undefined} onStarted={() => undefined} />);
    await screen.findByText("0 appraisals will be opened");
    expect((screen.getByRole("button", { name: "Start appraisals" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
