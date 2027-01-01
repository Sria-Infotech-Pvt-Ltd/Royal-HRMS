// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { NeededSkill } from "@/types/employeeSkill";

vi.mock("@/components/employees/SkillSearchBox", () => ({
  default: ({ query, problem, onQueryChange, onAdd }: { query: string; problem: string | null; onQueryChange: (value: string) => void; onAdd: (value: string) => void }) => (
    <>
      <input aria-label="Skill" value={query} onChange={event => onQueryChange(event.target.value)} />
      <button type="button" onClick={() => onAdd(query)}>Add</button>
      {problem && <p role="alert">{problem}</p>}
    </>
  ),
}));
import PositionSkillsModal from "./PositionSkillsModal";

afterEach(cleanup);

const TALLY: NeededSkill = { skill_name: "Tally", importance: "required", responsibility: "" };

function show(onSave = vi.fn().mockResolvedValue(undefined), skills: NeededSkill[] = [TALLY]) {
  const onClose = vi.fn();
  render(<PositionSkillsModal positionTitle="Payroll Executive" skills={skills} isSaving={false} onSave={onSave} onClose={onClose} />);
  return { onSave, onClose };
}
const typeSkill = (value: string) => fireEvent.change(screen.getByLabelText("Skill"), { target: { value } });
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));

describe("PositionSkillsModal", () => {
  it("saves the whole list, a name still in the box included, and closes", async () => {
    const { onSave, onClose } = show();
    fireEvent.change(screen.getByLabelText("Importance of Tally"), { target: { value: "helpful" } });
    fireEvent.change(screen.getByLabelText("What Tally is needed for"), { target: { value: " monthly payroll " } });
    typeSkill("Excel");
    save();
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(onSave).toHaveBeenCalledWith([
      { skill_name: "Tally", importance: "helpful", responsibility: "monthly payroll" }, { skill_name: "Excel", importance: "required", responsibility: "" },
    ]);
  });

  it("refuses a repeated name and more than thirty skills", () => {
    show();
    typeSkill("tally");
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(screen.getByRole("alert").textContent).toContain("already in this list");
    cleanup();
    show(undefined, Array.from({ length: 30 }, (_, index) => ({ ...TALLY, skill_name: `Skill ${index}` })));
    typeSkill("One more");
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(screen.getByRole("alert").textContent).toContain("30");
  });

  it("stays open with the reason when saving fails", async () => {
    const { onClose } = show(vi.fn().mockRejectedValue({ message: "The list was refused.", response: { status: 400, data: { message: "The list was refused." } } }));
    save();
    expect((await screen.findByRole("alert")).textContent).toBeTruthy();
    expect(onClose).not.toHaveBeenCalled();
  });
});
