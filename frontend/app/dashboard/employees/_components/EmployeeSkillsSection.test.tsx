// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { API } from "@/lib/api/endpoints";

const put = vi.fn();
const showToast = vi.fn();
const confirmDialog = vi.fn();
let suggestions: string[] = [];
let askedFor: { jobTitle?: string; chosen?: string[] } = {};
vi.mock("@/lib/clientApi", () => ({ default: { put: (...args: unknown[]) => put(...args) } }));
vi.mock("@/hooks/useSkillSuggestions", () => ({ useSkillSuggestions: (_: string, options: typeof askedFor) => { askedFor = options; return suggestions; } }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast }) }));
vi.mock("@/components/DialogProvider", () => ({ confirmDialog: (...args: unknown[]) => confirmDialog(...args) }));

import { useSkillsEditor } from "@/hooks/useSkillsEditor";
import EmployeeSkillsSection from "./EmployeeSkillsSection";
import type { SkillNeeds } from "@/types/employeeSkill";

const NEEDS: SkillNeeds = {
  is_ready: false, waiting_message: "", source: "job_title", position: "Automation Associate", required_count: 5, met_count: 2,
  gaps: [{ skill_name: "Selenium", responsibility: "", alternatives: [], builds_on: "" }], strengthen: [], next_steps: [],
};

const onSaved = vi.fn();
const onClose = vi.fn();

/** The profile panel's own wiring: close button and section. */
function Panel({ canEdit = true, employeeUuid = "u-1" }) {
  const editor = useSkillsEditor();
  return (
    <>
      <button onClick={async () => { if (await editor.confirmClose()) onClose(); }}>Close panel</button>
      <EmployeeSkillsSection
        employeeUuid={employeeUuid} skills={{ primary_skills: ["React", "Python"], secondary_skills: ["Git"] }} isLoading={false}
        canEdit={canEdit} editor={editor} onSaved={onSaved} needs={NEEDS}
      />
    </>
  );
}
const button = (name: string) => screen.getByRole("button", { name }) as HTMLButtonElement;
const edit = () => { render(<Panel />); fireEvent.click(button("Edit Skills")); };
const type = (add: string, text: string) => {
  fireEvent.click(button(add));
  fireEvent.change(screen.getByRole("combobox", { name: add }), { target: { value: text } });
};
const enter = (add: string) => fireEvent.keyDown(screen.getByRole("combobox", { name: add }), { key: "Enter" });
const skillsIn = (group: string) => within(screen.getByRole("region", { name: group })).queryAllByRole("button", { name: /^Remove/ }).map(item => item.getAttribute("aria-label")?.slice(7));

beforeEach(() => { [put, showToast, confirmDialog, onSaved, onClose].forEach(mock => mock.mockReset()); suggestions = []; });
afterEach(() => cleanup());

describe("Employee skills in the profile panel", () => {
  it("adds, removes and saves both lists, including a name still in the search box, then shows the saved skills", async () => {
    put.mockResolvedValue({ data: { data: { primary_skills: ["React", "Django"], secondary_skills: ["Git", "Docker"] } } });
    edit();
    expect(button("Save Changes").disabled).toBe(true);
    fireEvent.click(button("Remove Python"));
    expect(within(screen.getByRole("region", { name: "Employee Skills" })).getByRole("status").textContent).toBe("1 unsaved change");
    type("Add Primary Skill", "  Django ");
    enter("Add Primary Skill");
    type("Add Secondary Skill", "Docker");
    fireEvent.click(button("Save Changes"));
    await waitFor(() => expect(onSaved).toHaveBeenCalledTimes(1));
    expect(put).toHaveBeenCalledWith(API.employees.skills("u-1"), { primary_skills: ["React", "Django"], secondary_skills: ["Git", "Docker"] });
    expect(showToast).toHaveBeenCalledWith("Skills saved.", "success");
    expect(screen.queryByRole("button", { name: "Save Changes" })).toBeNull();
    expect(screen.getByText("Docker")).toBeTruthy();
    expect(screen.queryByText("Python")).toBeNull();
  });

  it("refuses an empty name, a duplicate and a skill of the other list, and does not save them", () => {
    edit();
    type("Add Primary Skill", "react");
    enter("Add Primary Skill");
    expect(screen.getByRole("alert").textContent).toBe("react is already in this list.");
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "GIT" } });
    fireEvent.click(button("Save Changes"));
    expect(screen.getByRole("alert").textContent).toBe("GIT is already a secondary skill.");
    fireEvent.change(screen.getByRole("combobox"), { target: { value: " " } });
    enter("Add Primary Skill");
    expect(screen.getByRole("alert").textContent).toBe("A skill cannot be empty.");
    expect(put).not.toHaveBeenCalled();
    expect(skillsIn("Primary Skills")).toEqual(["React", "Python"]);
  });

  it("offers matching skills not chosen yet, and a new name last", () => {
    suggestions = ["React", "React Native", "Redux"];
    edit();
    type("Add Primary Skill", "rea");
    expect(screen.getAllByRole("option").map(option => option.textContent)).toEqual(["React Native", " Add “rea” as a new skill"]);
    fireEvent.keyDown(screen.getByRole("combobox"), { key: "ArrowDown" });
    enter("Add Primary Skill");
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "Rust" } });
    fireEvent.mouseDown(screen.getByRole("option", { name: /new skill/ }));
    expect(skillsIn("Primary Skills")).toEqual(["React", "Python", "React Native", "Rust"]);
  });

  it("starts from an Add button too, with the list for this job open at once, and starts closed the next time", () => {
    suggestions = ["Selenium", "Java"];
    render(<Panel />);
    expect(within(screen.getByRole("region", { name: "Skills summary" })).getByText("Selenium")).toBeTruthy();
    fireEvent.click(button("Add Primary Skill"));
    const box = screen.getByRole("combobox", { name: "Add Primary Skill" });
    expect(document.activeElement).toBe(box);
    expect(askedFor).toMatchObject({ jobTitle: "Automation Associate", chosen: ["React", "Python", "Git"] });
    fireEvent.mouseDown(screen.getByRole("option", { name: "Selenium" }));
    expect(skillsIn("Primary Skills")).toEqual(["React", "Python", "Selenium"]);
    expect(within(screen.getByRole("region", { name: "Primary Skills" })).getByTitle("Not saved yet").textContent).toBe("Selenium");
    expect(button("Save Changes").disabled).toBe(false);
    expect(fireEvent.mouseDown(button("Save Changes"))).toBe(false);   // the search box keeps the focus, so nothing moves under the pointer
    fireEvent.click(button("Cancel"));
    fireEvent.click(button("Edit Skills"));
    expect(screen.queryByRole("combobox")).toBeNull();
  });

  it("shows a loading state, then the server's reason with the edit kept when saving fails", async () => {
    let fail: (reason: unknown) => void = () => {};
    put.mockReturnValue(new Promise((_, reject) => { fail = reject; }));
    edit();
    fireEvent.click(button("Remove Git"));
    fireEvent.click(button("Save Changes"));
    expect((await screen.findByRole("button", { name: "Saving…" }) as HTMLButtonElement).disabled).toBe(true);
    expect(button("Cancel").disabled).toBe(true);
    fail({ response: { status: 400, data: { message: "An employee can have up to 50 skills in all." } } });
    expect((await screen.findByRole("alert")).textContent).toContain("up to 50 skills");
    expect(skillsIn("Secondary Skills")).toEqual([]);
    expect(showToast).not.toHaveBeenCalled();
    expect(onSaved).not.toHaveBeenCalled();
  });

  it("warns before closing with unsaved changes, and Cancel restores the saved skills", async () => {
    edit();
    fireEvent.click(button("Close panel"));
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
    expect(confirmDialog).not.toHaveBeenCalled();
    fireEvent.click(button("Remove Python"));
    confirmDialog.mockResolvedValueOnce(false).mockResolvedValueOnce(true);
    fireEvent.click(button("Close panel"));
    await waitFor(() => expect(confirmDialog).toHaveBeenCalledTimes(1));
    expect(onClose).toHaveBeenCalledTimes(1);
    fireEvent.click(button("Close panel"));
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(2));
    fireEvent.click(button("Cancel"));
    expect(screen.getByText("Python")).toBeTruthy();
    expect(button("Edit Skills")).toBeTruthy();
  });

  it("offers no editing to someone who may not, or before the record has loaded", () => {
    for (const panel of [<Panel key="a" canEdit={false} />, <Panel key="b" employeeUuid="" />]) {
      render(panel);
      expect(screen.queryByRole("button", { name: /Edit Skills|Add/ })).toBeNull();
      cleanup();
    }
  });
});
