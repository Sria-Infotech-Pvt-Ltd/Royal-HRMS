// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ComponentProps } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DocumentReadingState, DocumentResult } from "@/types/documentReading";
import ScanFillModal from "./ScanFillModal";

afterEach(cleanup);

const STATE: DocumentReadingState = {
  is_ready: true, waiting_message: "", can_read_pictures: true, has_consent: false, consent_text_version: "1", consent_history: [], readings: [],
};
const RESULT: DocumentResult = {
  token: "t1", document_type: "pan_card",
  fields: [
    { field: "pan_number", value: "••••234F", current: "", is_same: false },
    { field: "full_name", value: "Asha Rao", current: "Asha R", is_same: false },
  ],
};
const file = new File(["x"], "pan.png", { type: "image/png" });

function show(props: Partial<ComponentProps<typeof ScanFillModal>> = {}) {
  const calls = { onRead: vi.fn(), onApply: vi.fn(), onClose: vi.fn() };
  render(<ScanFillModal state={STATE} result={null} isBusy={false} error="" {...calls} {...props} />);
  return calls;
}

describe("Scan & fill", () => {
  it("reads nothing before the consent is recorded", () => {
    const { onRead } = show({ chosen: { file, documentType: "aadhaar_card" } });
    const read = screen.getByRole("button", { name: "Read document" });
    expect(read).toHaveProperty("disabled", true);
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(read);
    expect(onRead).toHaveBeenCalledWith(file, "aadhaar_card", true);
  });

  it("does not ask again while consent is on record, and needs a file", () => {
    show({ state: { ...STATE, has_consent: true } });
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(screen.getByRole("button", { name: "Read document" })).toHaveProperty("disabled", true);
  });

  it("ticks what is empty; something different on record is only replaced when it is ticked", () => {
    const { onApply } = show({ result: RESULT, state: { ...STATE, has_consent: true } });
    expect(screen.getByLabelText("PAN")).toHaveProperty("checked", true);
    expect(screen.getByLabelText("Full name")).toHaveProperty("checked", false);
    const fill = screen.getByRole("button", { name: "Fill in the ticked details" });
    fireEvent.click(fill);
    expect(onApply).toHaveBeenLastCalledWith(["pan_number"]);
    fireEvent.click(screen.getByLabelText("Full name"));
    fireEvent.click(fill);
    expect(onApply).toHaveBeenLastCalledWith(["pan_number", "full_name"]);
  });

  it("says when nothing was recognised, when pictures cannot be read, and what went wrong", () => {
    show({ result: { ...RESULT, fields: [] }, state: { ...STATE, can_read_pictures: false }, error: "The file is too large." });
    expect(screen.getByText(/No details could be recognised/)).toBeTruthy();
    expect(screen.getByText(/Photos and scans cannot be read on this server yet/)).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toBe("The file is too large.");
  });
});
