// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { JobTemplate, OrgUnit } from "@/types/orgStructure";

const post = vi.hoisted(() => vi.fn());
vi.mock("@/lib/clientApi", () => ({ default: { post } }));
vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string, vars?: Record<string, string | number>) => text.replace(/\{(\w+)\}/g, (_match, key: string) => String(vars?.[key] ?? "")) }));

import AddPositionModal from "./AddPositionModal";

const unit: OrgUnit = { id: "u1", name: "Platform", code: "", parent: null, cost_center: "", is_active: true, is_department_level: false, position_count: 0, child_count: 0, created_at: "", updated_at: "" };
const jobs: JobTemplate[] = [
  { id: "a1", name: "Job Template A1", band: "A1", is_active: true }, { id: "b2", name: "Job Template B2", band: "B2", is_active: true },
  { id: "old", name: "SAP Architect", band: "L5", is_active: false },
];
const grade = () => screen.getByLabelText<HTMLSelectElement>(/^Grade/);

function mount() {
  post.mockResolvedValue({ data: { data: { id: "p1" } } });
  render(<AddPositionModal unit={unit} jobs={jobs} branches={[]} branchList={{ refetch: vi.fn() }} hasChief onClose={vi.fn()} onCreated={vi.fn()} />);
  fireEvent.change(screen.getByPlaceholderText("e.g. Senior ABAP Consultant"), { target: { value: "Analyst" } });
}
function choose(current: RegExp, wanted: string) {
  fireEvent.click(screen.getByRole("button", { name: current }));
  fireEvent.click(screen.getByText(wanted));
}
async function created() {
  fireEvent.click(screen.getByRole("button", { name: "Create position" }));
  await waitFor(() => expect(post).toHaveBeenCalled());
  return post.mock.calls[0][1];
}

afterEach(() => { cleanup(); post.mockReset(); });

describe("Add position", () => {
  it("offers the eight grades in a dropdown", async () => {
    mount();
    expect(Array.from(grade().options).map(option => option.value)).toEqual(["", "A1", "A2", "A3", "B1", "B2", "C1", "C2", "D1"]);
    fireEvent.change(grade(), { target: { value: "C2" } });
    expect(await created()).toMatchObject({ title: "Analyst", grade: "C2", job_template: null });
  });

  it("fills in the grade of the chosen job template and keeps the title as typed", async () => {
    mount();
    choose(/None/, "Job Template B2");
    expect([grade().value, grade().disabled]).toEqual(["B2", true]);
    expect(screen.getByText("Filled in by the job template.")).toBeTruthy();
    expect(await created()).toMatchObject({ title: "Analyst", grade: "B2", job_template: "b2" });
  });

  it("opens the grade again without a job template, and does not offer the earlier templates", () => {
    mount();
    choose(/None/, "Job Template A1");
    choose(/Job Template A1/, "None");
    expect([grade().value, grade().disabled]).toEqual(["A1", false]);
    fireEvent.click(screen.getByRole("button", { name: /None/ }));
    expect(screen.queryByText(/SAP Architect/)).toBeNull();
  });
});
