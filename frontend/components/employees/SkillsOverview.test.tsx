// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { SkillNeeds, SkillToDevelop } from "@/types/employeeSkill";
import SkillsOverview from "./SkillsOverview";
import SkillsSummary from "./SkillsSummary";

afterEach(cleanup);

const skill = (name: string, details: Partial<SkillToDevelop> = {}): SkillToDevelop => ({ skill_name: name, responsibility: "", alternatives: [], builds_on: "", ...details });
const NEEDS: SkillNeeds = {
  is_ready: true, waiting_message: "", source: "position", position: "Payroll Executive", required_count: 3, met_count: 1,
  gaps: [skill("Tally", { responsibility: "monthly payroll" })], strengthen: [skill("Excel")], next_steps: [skill("Power BI", { builds_on: "SQL" })],
};
const show = (needs: Partial<SkillNeeds> = {}) => render(<SkillsOverview primaryCount={2} secondaryCount={1} needs={{ ...NEEDS, ...needs }} />);

describe("SkillsOverview", () => {
  it("sums up the skills, the gaps and what to develop for the skills written on the position", () => {
    show();
    expect(screen.getByRole("region", { name: "Skills summary" }).textContent).toContain("Payroll Executive · 2 primary and 1 secondary skills");
    expect(screen.getByText("1 of 3 required skills covered")).toBeTruthy();
    for (const text of ["Tally", "for monthly payroll", "Excel", "Power BI", "goes well with SQL"]) expect(screen.getByText(text)).toBeTruthy();
    expect(screen.queryByText(/usual for this job title/)).toBeNull();
  });

  it("says that the skills are only the usual ones while nobody has written them on the position", () => {
    show({ source: "job_title", strengthen: [], gaps: [skill("Selenium", { alternatives: ["Playwright", "Cypress"] })] });
    for (const text of ["1 of 3 skills usual for this role covered", "or Playwright, Cypress", "Usual for this job title and not on the record yet."]) expect(screen.getByText(text)).toBeTruthy();
    expect(screen.getByText("Compared with the skills usual for this job title.")).toBeTruthy();
    expect(screen.queryByText(/Organization Management/)).toBeNull();     // the organisation chart has no skills to fill in
  });

  it("stays on the page when all is covered, and without a job title", () => {
    show({ met_count: 3, gaps: [], strengthen: [], next_steps: [] });
    expect(screen.getByText("Every skill this role needs is covered.")).toBeTruthy();
    cleanup();
    show({ source: "", position: "", required_count: 0, met_count: 0, gaps: [], strengthen: [], next_steps: [] });
    expect(screen.getByText("2 primary and 1 secondary skills")).toBeTruthy();
    expect(screen.getByText(/skill gaps cannot be worked out yet/)).toBeTruthy();
  });
});

describe("SkillsSummary", () => {
  it("shows both lists and offers only the older core skills that are not in them", () => {
    const onSecondaryChange = vi.fn();
    render(<SkillsSummary primary={["Python"]} secondary={["Git"]} earlierText="python, Django, SQL" onSecondaryChange={onSecondaryChange} />);
    expect(screen.queryByRole("button", { name: "Add python to the secondary skills" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Add Django to the secondary skills" }));
    expect(onSecondaryChange).toHaveBeenLastCalledWith(["Git", "Django"]);
    fireEvent.click(screen.getByRole("button", { name: "Add all" }));
    expect(onSecondaryChange).toHaveBeenLastCalledWith(["Git", "Django", "SQL"]);
  });
});
