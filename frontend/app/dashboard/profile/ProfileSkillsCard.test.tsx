// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { API } from "@/lib/api/endpoints";
import type { EmployeeSkill } from "@/types/employeeSkill";

// My Profile → Skills & Certificates: skills are added one by one, each with an optional certificate, and can be removed.
const post = vi.fn();
const remove = vi.fn();
const refetch = vi.fn();
let skills: EmployeeSkill[];
let isConfirmed: boolean;
let suggestions: string[] = [];

vi.mock("@/hooks/useFetch", () => ({
  useFetch: () => ({ data: { results: skills, count: skills.length }, loading: false, error: null, refetch }),
}));
vi.mock("@/lib/clientApi", () => ({
  default: { post: (...args: unknown[]) => post(...args), delete: (...args: unknown[]) => remove(...args) },
}));
vi.mock("@/components/DialogProvider", () => ({ confirmDialog: async () => isConfirmed }));

vi.mock("@/hooks/useSkillSuggestions", () => ({ useSkillSuggestions: () => suggestions }));

import ProfileSkillsCard from "./ProfileSkillsCard";

function skill(overrides: Partial<EmployeeSkill>): EmployeeSkill {
  return {
    id: "skill-1", skill_name: "Python", is_primary: false, certificate_name: "", certificate_size: null, certificate_url: null,
    created_at: "2026-12-04T09:00:00Z", ...overrides,
  };
}

beforeEach(() => {
  post.mockReset().mockResolvedValue({ data: {} });
  remove.mockReset().mockResolvedValue({ data: {} });
  refetch.mockReset();
  skills = [];
  isConfirmed = true;
  suggestions = [];
});
afterEach(() => cleanup());

describe("ProfileSkillsCard", () => {
  it("adds a skill with its certificate, then clears the form for the next one", async () => {
    render(<ProfileSkillsCard />);
    const name = screen.getByLabelText("Skill name") as HTMLInputElement;
    const file = new File(["%PDF-1.4"], "python.pdf", { type: "application/pdf" });
    fireEvent.change(name, { target: { value: "  Python  " } });
    fireEvent.change(screen.getByLabelText("Certificate (optional)"), { target: { files: [file] } });
    fireEvent.click(screen.getByRole("button", { name: /Add/ }));

    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    const [url, body] = post.mock.calls[0] as [string, FormData];
    expect(url).toBe(API.employees.mySkills);
    expect(body.get("skill_name")).toBe("Python");
    expect((body.get("certificate") as File).name).toBe("python.pdf");
    await waitFor(() => expect(name.value).toBe(""));
    expect(refetch).toHaveBeenCalled();
  });

  it("adds a skill without a certificate", async () => {
    render(<ProfileSkillsCard />);
    fireEvent.change(screen.getByLabelText("Skill name"), { target: { value: "Tally ERP" } });
    fireEvent.click(screen.getByRole("button", { name: /Add/ }));
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    const body = post.mock.calls[0][1] as FormData;
    expect(body.get("certificate")).toBeNull();
  });

  it("fills the name from the list of skills for the job, without the ones already added", async () => {
    suggestions = ["Python", "Selenium", "Java"];
    skills = [skill({})];
    render(<ProfileSkillsCard jobTitle="Automation Associate" />);
    const name = screen.getByLabelText("Skill name") as HTMLInputElement;
    fireEvent.focus(name);
    expect(screen.getAllByRole("option").map(option => option.textContent)).toEqual(["Selenium", "Java"]);
    fireEvent.mouseDown(screen.getByRole("option", { name: "Selenium" }));
    expect(name.value).toBe("Selenium");
    expect(screen.queryByRole("listbox")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Add/ }));
    await waitFor(() => expect((post.mock.calls[0][1] as FormData).get("skill_name")).toBe("Selenium"));
  });

  it("cannot add without a name, and shows the server's reason when it refuses", async () => {
    post.mockRejectedValue({ response: { status: 400, data: { message: "This skill is already on your profile." } } });
    render(<ProfileSkillsCard />);
    expect(screen.getByRole("button", { name: /Add/ }).hasAttribute("disabled")).toBe(true);
    fireEvent.change(screen.getByLabelText("Skill name"), { target: { value: "Python" } });
    fireEvent.click(screen.getByRole("button", { name: /Add/ }));
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toContain("This skill is already on your profile.");
  });

  it("lists each skill with its certificate, and removes one after confirming", async () => {
    skills = [
      skill({ id: "skill-1", skill_name: "Python", certificate_name: "python.pdf", certificate_size: 2048, certificate_url: "http://localhost:8000/api/employees/me/skills/skill-1/certificate/" }),
      skill({ id: "skill-2", skill_name: "Forklift operation" }),
    ];
    render(<ProfileSkillsCard />);
    expect(screen.getByText("python.pdf · 2 KB")).toBeTruthy();
    expect(screen.getByText("No certificate")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Preview document" }).getAttribute("href")).toContain("/skills/skill-1/certificate/");

    fireEvent.click(screen.getAllByRole("button", { name: "Remove" })[1]);
    await waitFor(() => expect(remove).toHaveBeenCalledWith(API.employees.mySkill("skill-2")));
  });

  it("keeps the skill when removing is not confirmed", async () => {
    isConfirmed = false;
    skills = [skill({ id: "skill-1" })];
    render(<ProfileSkillsCard />);
    fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    await new Promise(resolve => setTimeout(resolve, 0));
    expect(remove).not.toHaveBeenCalled();
  });

  it("marks primary and secondary skills", () => {
    skills = [skill({ id: "a", skill_name: "Python", is_primary: true }), skill({ id: "b", skill_name: "Git" })];
    render(<ProfileSkillsCard />);
    expect(screen.getByText("Primary")).toBeTruthy();
    expect(screen.getByText("Secondary")).toBeTruthy();
  });
});
