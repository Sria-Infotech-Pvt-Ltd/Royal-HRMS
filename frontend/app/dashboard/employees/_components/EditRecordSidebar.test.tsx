// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import EditRecordSidebar from "./EditRecordSidebar";

beforeEach(() => window.localStorage.clear());
afterEach(() => cleanup());

it("folds to icons and back, and remembers it", () => {
  const { container, unmount } = render(<EditRecordSidebar currentStep={0} onStepClick={vi.fn()} hasMissing={false} />);
  expect(container.querySelector(".is-narrow")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Fold the step list" }));
  expect(container.querySelector(".is-narrow")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Employment" })).toBeTruthy();   // the icon still says what it is
  unmount();
  render(<EditRecordSidebar currentStep={0} onStepClick={vi.fn()} hasMissing={false} />);
  fireEvent.click(screen.getByRole("button", { name: "Show the step names" }));
  expect(screen.getByRole("button", { name: "Fold the step list" })).toBeTruthy();
});

it("opens any section in any order", () => {
  const onStepClick = vi.fn();
  render(<EditRecordSidebar currentStep={0} onStepClick={onStepClick} hasMissing />);
  fireEvent.click(screen.getByRole("button", { name: /Family/ }));
  expect(onStepClick).toHaveBeenCalledWith(4);
});
