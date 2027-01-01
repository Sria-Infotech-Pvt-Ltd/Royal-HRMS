// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { useState } from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

vi.mock("@/hooks/useI18n", () => ({
  useT: () => (text: string, params?: Record<string, string | number>) =>
    text.replace(/\{(\w+)\}/g, (_, key: string) => String(params?.[key] ?? "")),
}));
let suggestions: string[] = [];
vi.mock("@/hooks/useSkillSuggestions", () => ({ useSkillSuggestions: () => suggestions }));

import SkillTagInput from "./SkillTagInput";

afterEach(() => { cleanup(); suggestions = []; });

function Harness({ initial = [] as string[], other = [] as string[] }) {
  const [skills, setSkills] = useState(initial);
  return (
    <>
      <SkillTagInput label="Primary Skills" value={skills} onChange={setSkills} otherSkills={other} otherKind="secondary" />
      <output data-testid="value">{skills.join("|")}</output>
    </>
  );
}

const input = () => screen.getByRole("combobox");
const value = () => screen.getByTestId("value").textContent;

describe("SkillTagInput", () => {
  it("adds skills with Enter and with a comma, trimmed", () => {
    render(<Harness />);
    fireEvent.change(input(), { target: { value: "  Python " } });
    fireEvent.keyDown(input(), { key: "Enter" });
    fireEvent.change(input(), { target: { value: "Django" } });
    fireEvent.keyDown(input(), { key: "," });
    expect(value()).toBe("Python|Django");
    expect(screen.getByText("Python")).toBeTruthy();
  });

  it("refuses a duplicate ignoring case and one already in the other list, saying why", () => {
    render(<Harness initial={["Python"]} other={["Git"]} />);
    fireEvent.change(input(), { target: { value: "python" } });
    fireEvent.keyDown(input(), { key: "Enter" });
    expect(screen.getByRole("alert").textContent).toBe("python is already in this list.");
    fireEvent.change(input(), { target: { value: "git" } });
    fireEvent.keyDown(input(), { key: "Enter" });
    expect(screen.getByRole("alert").textContent).toBe("git is already a secondary skill.");
    expect(value()).toBe("Python");
  });

  it("removes one chip, the last one with Backspace, and all with Clear all", () => {
    render(<Harness initial={["Python", "Java", "Flutter"]} />);
    fireEvent.click(screen.getByRole("button", { name: "Remove Java" }));
    expect(value()).toBe("Python|Flutter");
    fireEvent.keyDown(input(), { key: "Backspace" });
    expect(value()).toBe("Python");
    fireEvent.click(screen.getByRole("button", { name: "Clear all" }));
    expect(value()).toBe("");
  });

  it("offers suggestions not yet chosen and picks one with the arrow keys", () => {
    suggestions = ["Python", "PySpark"];
    render(<Harness initial={["Python"]} />);
    fireEvent.focus(input());
    fireEvent.change(input(), { target: { value: "py" } });
    const options = screen.getAllByRole("option");
    expect(options.map(option => option.textContent)).toEqual(["PySpark"]);
    fireEvent.keyDown(input(), { key: "ArrowDown" });
    fireEvent.keyDown(input(), { key: "Enter" });
    expect(value()).toBe("Python|PySpark");
  });

  it("opens with the list before anything is typed, picks with the mouse, and Escape closes it", () => {
    suggestions = ["Selenium", "Java"];
    render(<Harness />);
    expect(screen.queryByRole("listbox")).toBeNull();
    fireEvent.focus(input());
    fireEvent.mouseDown(screen.getByRole("option", { name: "Selenium" }));
    expect(value()).toBe("Selenium");
    expect(screen.getAllByRole("option").map(option => option.textContent)).toEqual(["Java"]);
    fireEvent.keyDown(input(), { key: "Escape" });
    expect(screen.queryByRole("listbox")).toBeNull();
  });
});
