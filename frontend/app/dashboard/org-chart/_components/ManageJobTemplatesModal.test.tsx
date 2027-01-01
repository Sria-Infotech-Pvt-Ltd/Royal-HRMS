// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { API } from "@/lib/api/endpoints";
import { GRADES } from "@/lib/jobGrades";
import type { JobTemplate } from "@/types/orgStructure";

const patch = vi.hoisted(() => vi.fn());
vi.mock("@/lib/clientApi", () => ({ default: { patch } }));
vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string, vars?: Record<string, string | number>) => text.replace(/\{(\w+)\}/g, (_match, key: string) => String(vars?.[key] ?? "")) }));

import ManageJobTemplatesModal from "./ManageJobTemplatesModal";

const jobs: JobTemplate[] = [
  { id: "old", name: "SAP Architect", band: "L5", is_active: false },
  ...GRADES.map(grade => ({ id: grade, name: `Job Template ${grade}`, band: grade, is_active: true })),
];
const nameOf = (grade: string) => screen.getByRole<HTMLInputElement>("textbox", { name: `Name of the job template for grade ${grade}` });
function mount(canEdit = true) {
  const onChanged = vi.fn();
  render(<ManageJobTemplatesModal jobs={jobs} canEdit={canEdit} onClose={vi.fn()} onChanged={onChanged} />);
  return onChanged;
}
function rename(grade: string, value: string) {
  fireEvent.change(nameOf(grade), { target: { value } });
  fireEvent.blur(nameOf(grade));
}

afterEach(() => { cleanup(); patch.mockReset(); });

describe("Manage job templates", () => {
  it("lists one template per grade, without adding, switching off or deleting", () => {
    mount();
    expect(screen.getAllByRole("textbox").map(input => (input as HTMLInputElement).value)).toEqual(GRADES.map(grade => `Job Template ${grade}`));
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(screen.getAllByRole("button").map(button => button.textContent?.trim()).filter(Boolean)).toEqual(["Close"]);
  });

  it("saves a new name, and puts the old one back when it is refused or empty", async () => {
    patch.mockResolvedValueOnce({}).mockRejectedValueOnce({ message: "This name is taken." });
    const onChanged = mount();
    rename("B1", " Associate ");
    await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
    expect(patch).toHaveBeenCalledWith(API.orgStructure.jobTemplates.detail("B1"), { name: "Associate" });
    rename("C1", "Associate");
    expect(await screen.findByText("This name is taken.")).toBeTruthy();
    expect(nameOf("C1").value).toBe("Job Template C1");
    rename("D1", "  ");
    expect(nameOf("D1").value).toBe("Job Template D1");
    expect(patch).toHaveBeenCalledTimes(2);
  });

  it("only shows them to somebody who may not edit", () => {
    mount(false);
    expect(nameOf("A1").disabled).toBe(true);
  });
});
