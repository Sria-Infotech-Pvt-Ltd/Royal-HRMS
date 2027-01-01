// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import SuggestIconButton from "./SuggestIconButton";

afterEach(() => cleanup());

describe("the AI suggest icon", () => {
  it("is a small icon that keeps the name Suggest for screen readers, and fills the field when pressed", () => {
    const onClick = vi.fn();
    render(<SuggestIconButton onClick={onClick} title="Use the full name" />);
    const button = screen.getByRole("button", { name: "Suggest" });
    expect(button.textContent).toBe("");
    expect(button.title).toBe("Use the full name");
    expect(button.querySelector(".ti-sparkles")).toBeTruthy();
    fireEvent.click(button);
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it("can still be pressed while there is nothing to suggest from, so the page can say what is missing", () => {
    const onClick = vi.fn();
    render(<SuggestIconButton onClick={onClick} state="waiting" />);
    const button = screen.getByRole<HTMLButtonElement>("button", { name: "Suggest" });
    expect(button.disabled).toBe(false);
    expect(button.className).toContain("is-waiting");
    fireEvent.click(button);
    expect(onClick).toHaveBeenCalled();
  });

  it("shows when the field already holds the suggestion, and while it is being looked up", () => {
    const { rerender } = render(<SuggestIconButton onClick={vi.fn()} state="done" />);
    expect(screen.getByRole("button", { name: "Filled" }).querySelector(".ti-circle-check")).toBeTruthy();
    rerender(<SuggestIconButton onClick={vi.fn()} isLoading />);
    expect(screen.getByRole("button", { name: "Suggest" }).getAttribute("aria-busy")).toBe("true");
  });
});
