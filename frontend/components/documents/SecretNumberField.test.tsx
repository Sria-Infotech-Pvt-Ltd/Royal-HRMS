// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { NUMBER_RULES } from "@/lib/statutoryNumbers";
import type { DocumentReadingRow } from "@/types/documentReading";
import SecretNumberField from "./SecretNumberField";

afterEach(cleanup);

const LOCK: DocumentReadingRow = {
  field: "pan_number", document_type: "pan_card", read_by: "HR", read_at: "2026-12-30T10:00:00Z", corrected_by: "", corrected_at: null, correction_reason: "", is_locked: true,
};
const seen: string[] = [];

/** The field inside a form that keeps its value, as the real screens do. */
function Form({ start = "", onFile, ...rest }: { start?: string; onFile?: string; onReveal?: () => Promise<string>; lock?: { row: DocumentReadingRow; onReason: (reason: string) => void } }) {
  const [value, setValue] = useState(start);
  return <SecretNumberField label="PAN" rule={NUMBER_RULES.pan_number} value={value} onFile={onFile} onChange={next => { seen.push(next); setValue(next); }} {...rest} />;
}
const box = () => screen.getByLabelText("PAN") as HTMLInputElement;

describe("SecretNumberField", () => {
  it("is an ordinary box while nothing is on file", () => {
    render(<Form />);
    fireEvent.change(box(), { target: { value: "abcde1234f" } });
    expect(box().value).toBe("ABCDE1234F");
    expect(screen.queryByRole("button", { name: "Change" })).toBeNull();
  });

  it("shows the number on file hidden, and replaces it only by a complete new one", () => {
    seen.length = 0;
    render(<Form start="••••234F" />);
    expect([box().value, box().readOnly]).toEqual(["••••234F", true]);
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.change(box(), { target: { value: "PQRST" } });
    expect(seen.at(-1)).toBe("••••234F");   // half typed: the form still holds the number on file
    expect(screen.getByText(/Until the new number is complete/)).toBeTruthy();
    fireEvent.change(box(), { target: { value: "PQRST6789K" } });
    expect(seen.at(-1)).toBe("PQRST6789K");
  });

  it("can go back to the number on file", () => {
    render(<Form onFile="••••234F" />);
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.change(box(), { target: { value: "PQRST6789K" } });
    fireEvent.click(screen.getByRole("button", { name: "Keep the number on file" }));
    expect([box().value, box().readOnly]).toEqual(["••••234F", true]);
  });

  it("offers the full number only to people who may see it, and hides it again", async () => {
    const { unmount } = render(<Form start="••••234F" />);
    expect(screen.queryByRole("button", { name: "Show PAN" })).toBeNull();
    unmount();
    const reveal = vi.fn().mockResolvedValue("ABCDE1234F");
    render(<Form start="••••234F" onReveal={reveal} />);
    fireEvent.click(screen.getByRole("button", { name: "Show PAN" }));
    await waitFor(() => expect(box().value).toBe("ABCDE1234F"));
    fireEvent.click(screen.getByRole("button", { name: "Hide PAN" }));
    expect(box().value).toBe("••••234F");
    expect(reveal).toHaveBeenCalledTimes(1);
  });

  it("says so when the number cannot be shown", async () => {
    render(<Form start="••••234F" onReveal={vi.fn().mockRejectedValue(new Error("403"))} />);
    fireEvent.click(screen.getByRole("button", { name: "Show PAN" }));
    expect(await screen.findByText("Could not show this number. Please try again.")).toBeTruthy();
    expect(box().value).toBe("••••234F");
  });

  it("a number read from a document needs a reason before it can be corrected", () => {
    const onReason = vi.fn();
    render(<Form start="••••234F" lock={{ row: LOCK, onReason }} />);
    expect(screen.queryByRole("button", { name: "Change" })).toBeNull();
    expect(screen.getByText(/Read from PAN Card on/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Correct" }));
    const go = screen.getByRole("button", { name: "Continue" });
    fireEvent.change(screen.getByLabelText("Reason for the correction"), { target: { value: "no" } });
    expect(go).toHaveProperty("disabled", true);
    fireEvent.change(screen.getByLabelText("Reason for the correction"), { target: { value: "Printed wrongly on the card" } });
    fireEvent.click(go);
    expect(onReason).toHaveBeenCalledWith("Printed wrongly on the card");
    expect(box().readOnly).toBe(false);
  });
});
