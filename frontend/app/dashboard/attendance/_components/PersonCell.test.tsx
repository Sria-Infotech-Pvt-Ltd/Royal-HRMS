// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string) => text }));

import { PersonCell } from "./SectionCard";

describe("PersonCell avatar", () => {
  afterEach(cleanup);
  it("shows the profile photo when there is one", () => {
    render(<PersonCell name="Asha Rao" employeeId="E1" photoUrl="https://files.example.com/a.png" />);
    expect(screen.getByRole("img", { name: "Asha Rao" }).getAttribute("src")).toBe("https://files.example.com/a.png");
  });

  it("shows initials when there is no photo", () => {
    render(<PersonCell name="Asha Rao" employeeId="E1" photoUrl={null} />);
    expect(screen.queryByRole("img")).toBeNull();
    expect(screen.getByText("AR")).toBeTruthy();
  });

  it("falls back to initials when the photo fails to load", () => {
    render(<PersonCell name="Asha Rao" employeeId="E1" photoUrl="https://files.example.com/missing.png" />);
    fireEvent.error(screen.getByRole("img", { name: "Asha Rao" }));
    expect(screen.getByText("AR")).toBeTruthy();
  });
});
