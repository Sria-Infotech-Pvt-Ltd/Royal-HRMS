// @vitest-environment jsdom
// The reason window: the reason is clearly required, explained, counted, and the confirm button says why it is disabled.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import ReasonModal from "./ReasonModal";

afterEach(cleanup);

function show(onConfirm = vi.fn()) {
  render(<ReasonModal title="Give a phone code" intro="Intro text" confirmLabel="Create code" isBusy={false} onConfirm={onConfirm} onClose={vi.fn()} />);
  return { onConfirm, field: screen.getByLabelText(/^Reason/) as HTMLTextAreaElement, button: screen.getByRole("button", { name: "Create code" }) as HTMLButtonElement };
}

describe("ReasonModal", () => {
  it("marks the reason as required, explains why, and focuses the field", () => {
    const { field } = show();
    expect(screen.getByText("(Required)")).toBeTruthy();
    expect(screen.getByText(/recorded in the audit log with who did it and why/)).toBeTruthy();
    expect(screen.getByText("Do not write medical or other private details.")).toBeTruthy();
    expect(field.required).toBe(true);
    expect(document.activeElement).toBe(field);
  });

  it("keeps the confirm button disabled with the reason in a tooltip and a helper line", () => {
    const { button } = show();
    expect(button.disabled).toBe(true);
    expect(button.title).toBe("Write a reason of at least 3 characters to continue.");
    expect(screen.getAllByText("Write a reason of at least 3 characters to continue.").length).toBeGreaterThan(0);
  });

  it("counts characters and shows an error only after the person typed or left the field", () => {
    const { field } = show();
    expect(screen.getByText("0 / 300")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(field.getAttribute("aria-invalid")).toBe("false");
    fireEvent.change(field, { target: { value: "ab" } });
    expect(screen.getByText("2 / 300")).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toBe("Please write at least 3 characters.");
    expect(field.getAttribute("aria-invalid")).toBe("true");
    expect(field.getAttribute("aria-describedby")).toContain(screen.getByRole("alert").id);
  });

  it("shows the error when the empty field is left", () => {
    const { field } = show();
    fireEvent.blur(field);
    expect(screen.getByRole("alert")).toBeTruthy();
  });

  it("confirms with the trimmed reason once it is long enough", () => {
    const { field, button, onConfirm } = show();
    fireEvent.change(field, { target: { value: "  Lost phone  " } });
    expect(screen.queryByRole("alert")).toBeNull();
    expect(button.disabled).toBe(false);
    expect(button.title).toBe("");
    fireEvent.click(button);
    expect(onConfirm).toHaveBeenCalledWith("Lost phone");
  });
});
