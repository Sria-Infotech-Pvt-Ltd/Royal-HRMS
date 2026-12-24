// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { isoDateFromToday } from "@/lib/requirementDates";
import WaiveModal from "./WaiveModal";

afterEach(cleanup);

function show(onConfirm = vi.fn()) {
  render(<WaiveModal personName="Asha Rao" requirementLabel="Profile photo" isBusy={false} onConfirm={onConfirm} onClose={vi.fn()} />);
  return { onConfirm, confirm: screen.getByRole("button", { name: "Waive requirement" }) as HTMLButtonElement };
}
const REASON = "Reason (kept in the audit log)";
const EXPIRY = "Waiver ends on (required, within 180 days)";

describe("WaiveModal", () => {
  it("needs a written reason of at least 3 characters, and warns against private details", () => {
    const { onConfirm, confirm } = show();
    expect(screen.getByText(/Do not write medical or other private details/)).toBeTruthy();
    expect(confirm.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText(REASON), { target: { value: " ab " } });
    expect(confirm.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText(REASON), { target: { value: "No camera on the shared phone" } });
    expect(confirm.disabled).toBe(false);
    fireEvent.click(confirm);
    expect(onConfirm).toHaveBeenCalledWith("No camera on the shared phone", isoDateFromToday(30));
  });

  it("starts 30 days ahead, allows at most 180, and cannot be given without an end date", () => {
    const { confirm } = show();
    const input = screen.getByLabelText(EXPIRY) as HTMLInputElement;
    expect(input.value).toBe(isoDateFromToday(30));
    expect(input.max).toBe(isoDateFromToday(180));
    fireEvent.change(screen.getByLabelText(REASON), { target: { value: "Medical" } });
    fireEvent.change(input, { target: { value: "" } });
    expect(confirm.disabled).toBe(true);
    fireEvent.change(input, { target: { value: isoDateFromToday(181) } });
    expect(confirm.disabled).toBe(true);
    fireEvent.change(input, { target: { value: isoDateFromToday(10) } });
    expect(confirm.disabled).toBe(false);
  });
});
