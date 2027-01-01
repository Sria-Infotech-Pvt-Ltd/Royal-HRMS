// @vitest-environment jsdom
// Title and job template of a position somebody holds: open for a superuser, after saying what the person will be called; locked for others.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { JobTemplate, OrgUnit, Position } from "@/types/orgStructure";

const confirmDialog = vi.hoisted(() => vi.fn());
vi.mock("@/components/DialogProvider", () => ({ confirmDialog }));
vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string, vars?: Record<string, string>) => text.replace(/\{(\w+)\}/g, (_match, key: string) => vars?.[key] ?? "") }));

import PositionDetailFields from "./PositionDetailFields";

const vacant: Position = {
  id: "p1", org_unit: "u1", org_unit_name: "Platform", job_template: null, job_template_name: null, title: "Analyst", grade: "L3", is_chief: false, is_active: true,
  holder: null, holder_name: null, holder_employee_id: null, holder_since: null, scheduled: null, branch: null, branch_name: null, reports_to: null, created_at: "", updated_at: "",
};
const held: Position = { ...vacant, holder: "person-1", holder_name: "Asha Holder", holder_since: "2026-01-01" };
const templated: Position = { ...held, job_template: "j1", job_template_name: "Job Template B1", grade: "B1" };
const earlier: Position = { ...held, job_template: "old", job_template_name: "SAP Architect", grade: "L5" };
const unit: OrgUnit = { id: "u1", name: "Platform", code: "", parent: null, cost_center: "", is_active: true, is_department_level: false, position_count: 1, child_count: 0, created_at: "", updated_at: "" };
const jobs: JobTemplate[] = [
  { id: "j1", name: "Job Template B1", band: "B1", is_active: true }, { id: "j2", name: "Job Template C2", band: "C2", is_active: true },
  { id: "old", name: "SAP Architect", band: "L5", is_active: false },
];

function mount(position: Position, { isSuperuser = true, canEdit = true, isSaved = true } = {}) {
  const onField = vi.fn().mockResolvedValue(isSaved);
  render(
    <PositionDetailFields position={position} units={[unit]} jobs={jobs} branches={[]} canEdit={canEdit} isSuperuser={isSuperuser} onField={onField}
      branchList={{ refetch: vi.fn() }} />,
  );
  return onField;
}

const gradeBox = () => screen.getByLabelText<HTMLSelectElement>("Grade");
const titleBox = () => screen.getByLabelText<HTMLInputElement>("Position title");
const button = (name: RegExp) => screen.getByRole<HTMLButtonElement>("button", { name });
function retitle(value: string) {
  fireEvent.change(titleBox(), { target: { value } });
  fireEvent.blur(titleBox());
}

afterEach(() => { cleanup(); confirmDialog.mockReset(); });

describe("A position somebody holds", () => {
  it("opens the title and the job template for a superuser, and keeps the org unit locked", () => {
    mount(held);
    expect(titleBox().disabled).toBe(false);
    expect(button(/None/).disabled).toBe(false);
    expect(button(/Platform/).disabled).toBe(true);
    expect(screen.getByText(/As a superuser you can change its title and job template/)).toBeTruthy();
  });

  it("locks all three for everybody else", () => {
    mount(held, { isSuperuser: false });
    expect([titleBox().disabled, button(/None/).disabled, button(/Platform/).disabled]).toEqual([true, true, true]);
    expect(screen.getByText(/its title, org unit and job template are locked/)).toBeTruthy();
  });

  it("names the person and the new designation, and saves after a yes", async () => {
    confirmDialog.mockResolvedValue(true);
    const onField = mount(held);
    retitle("  Senior Analyst ");
    await waitFor(() => expect(onField).toHaveBeenCalledWith("title", "Senior Analyst"));
    expect(confirmDialog.mock.calls[0][0].body).toContain("Asha Holder, so their designation will be “Senior Analyst”");
  });

  it("puts the old title back after a no, and after a refusal by the server", async () => {
    confirmDialog.mockResolvedValue(false);
    const onField = mount(held);
    retitle("Director");
    await waitFor(() => expect(titleBox().value).toBe("Analyst"));
    expect(onField).not.toHaveBeenCalled();
    cleanup();

    confirmDialog.mockResolvedValue(true);
    const refused = mount(held, { isSaved: false });
    retitle("Director");
    await waitFor(() => expect(refused).toHaveBeenCalled());
    await waitFor(() => expect(titleBox().value).toBe("Analyst"));
  });

  it("never sends an empty or an unchanged title", async () => {
    const onField = mount(held);
    retitle("   ");
    await waitFor(() => expect(titleBox().value).toBe("Analyst"));
    fireEvent.blur(titleBox());
    expect(confirmDialog).not.toHaveBeenCalled();
    expect(onField).not.toHaveBeenCalled();
  });

  it("takes the designation from the title, also with a job template", async () => {
    confirmDialog.mockResolvedValue(true);
    const onField = mount(templated);
    retitle("Senior Analyst");
    await waitFor(() => expect(onField).toHaveBeenCalledWith("title", "Senior Analyst"));
    expect(confirmDialog.mock.calls[0][0].body).toContain("their designation will be “Senior Analyst”");
  });

  it("changes the job template, and takes it away again, without a word about the designation", () => {
    const onField = mount(templated);
    fireEvent.click(button(/Job Template B1/));
    fireEvent.click(screen.getByText("Job Template C2"));
    expect(onField).toHaveBeenLastCalledWith("job_template", "j2");
    fireEvent.click(button(/Job Template B1/));
    fireEvent.click(screen.getByText("None"));
    expect(onField).toHaveBeenLastCalledWith("job_template", null);
    expect(confirmDialog).not.toHaveBeenCalled();
  });
});

describe("The grade", () => {
  it("is chosen from the list; an earlier one is shown until then", () => {
    const onField = mount(held, { isSuperuser: false });
    expect(gradeBox().selectedOptions[0].textContent).toBe("L3 (earlier grade)");
    expect(Array.from(gradeBox().options).map(option => option.value)).toEqual(["", "L3", "A1", "A2", "A3", "B1", "B2", "C1", "C2", "D1"]);
    fireEvent.change(gradeBox(), { target: { value: "B2" } });
    expect(onField).toHaveBeenCalledWith("grade", "B2");
  });

  it("comes from the job template when there is one of the structure", () => {
    mount(templated);
    expect([gradeBox().value, gradeBox().disabled]).toEqual(["B1", true]);
    cleanup();
    mount(earlier);
    expect([gradeBox().value, gradeBox().disabled]).toEqual(["L5", false]);
    expect(button(/SAP Architect \(no longer offered\)/)).toBeTruthy();
  });
});

describe("Other cases", () => {
  it("saves a vacant position at once, for anybody who may edit", async () => {
    const onField = mount(vacant, { isSuperuser: false });
    retitle("Senior Analyst");
    await waitFor(() => expect(onField).toHaveBeenCalledWith("title", "Senior Analyst"));
    expect(confirmDialog).not.toHaveBeenCalled();
  });

  it("shows everything locked and no note to somebody who may only look", () => {
    mount(held, { canEdit: false, isSuperuser: false });
    expect(titleBox().disabled).toBe(true);
    expect(screen.queryByText(/This position is filled/)).toBeNull();
  });
});
