// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { API } from "@/lib/api/endpoints";

const put = vi.fn();
vi.mock("@/lib/clientApi", () => ({ default: { put: (...args: unknown[]) => put(...args) } }));
vi.mock("@/hooks/useSkillSuggestions", () => ({ useSkillSuggestions: () => [] }));

import EmployeeSkillsRows from "./EmployeeSkillsRows";

const onSaved = vi.fn();
function show(props: Partial<Parameters<typeof EmployeeSkillsRows>[0]> = {}) {
  return render(<EmployeeSkillsRows employeeUuid="u-1" primarySkills={["Python"]} secondarySkills={[]} canEdit onSaved={onSaved} {...props} />);
}
const openEditor = () => fireEvent.click(screen.getByRole("button", { name: /^Edit/ }));

beforeEach(() => { put.mockReset(); onSaved.mockReset(); });
afterEach(() => cleanup());

describe("EmployeeSkillsRows", () => {
  it("saves both lists directly, including a skill typed but not confirmed with Enter", async () => {
    put.mockResolvedValue({ data: { data: { primary_skills: ["Python", "Django"], secondary_skills: ["SQL"] } } });
    show();
    openEditor();
    const [primary, secondary] = screen.getAllByRole("combobox");
    fireEvent.change(primary, { target: { value: "Django" } });
    fireEvent.keyDown(primary, { key: "Enter" });
    fireEvent.change(secondary, { target: { value: "SQL" } });
    fireEvent.blur(secondary);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(put).toHaveBeenCalledWith(API.employees.skills("u-1"), { primary_skills: ["Python", "Django"], secondary_skills: ["SQL"] });
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(screen.getByText("SQL")).toBeTruthy();
  });

  it("keeps the editor open with the server's reason when it refuses", async () => {
    put.mockRejectedValue({ response: { status: 400, data: { message: "An employee can have up to 50 skills in all." } } });
    show();
    openEditor();
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect((await screen.findByRole("alert")).textContent).toContain("up to 50 skills");
    expect(onSaved).not.toHaveBeenCalled();
    expect(screen.getAllByRole("combobox")).toHaveLength(2);
  });

  it("offers no editing on someone else's record or before the record has loaded", () => {
    show({ canEdit: false });
    expect(screen.queryByRole("button")).toBeNull();
    cleanup();
    show({ employeeUuid: "" });
    expect(screen.queryByRole("button")).toBeNull();
  });
});
