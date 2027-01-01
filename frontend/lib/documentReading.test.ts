import { describe, expect, it } from "vitest";
import type { DocumentReadingRow } from "@/types/documentReading";
import { documentLabel, isHiddenNumber, isReadableDocument, lockedRows, shownHidden, suggestedFields } from "./documentReading";
import { NUMBER_RULES } from "./statutoryNumbers";

const row = (field: string, isLocked: boolean): DocumentReadingRow => ({
  field, document_type: "pan_card", read_by: "HR", read_at: "2026-12-30T10:00:00Z", corrected_by: "", corrected_at: null, correction_reason: "", is_locked: isLocked,
});

describe("hidden numbers", () => {
  it("recognises both hidden forms and hides a number that was only just typed", () => {
    expect([isHiddenNumber("••••234F"), isHiddenNumber("XXXX XXXX 9012"), isHiddenNumber("ABCDE1234F"), isHiddenNumber("")]).toEqual([true, true, false, false]);
    expect(shownHidden("ABCDE1234F")).toBe("••••234F");
    expect(shownHidden("XXXX XXXX 9012")).toBe("XXXX XXXX 9012");
    expect(shownHidden("")).toBe("");
  });
});

describe("what a document offers", () => {
  it("ticks only what is still empty on the record", () => {
    expect(suggestedFields([
      { field: "pan_number", value: "••••234F", current: "", is_same: false },
      { field: "full_name", value: "Asha Rao", current: "Asha R", is_same: false },
      { field: "date_of_birth", value: "1998-02-03", current: "1998-02-03", is_same: true },
    ])).toEqual(["pan_number"]);
  });
  it("offers reading for identity and bank documents only", () => {
    expect([isReadableDocument("aadhaar_card"), isReadableDocument("cancelled_cheque"), isReadableDocument("degree_certificate"), isReadableDocument("other")]).toEqual([true, true, false, false]);
    expect(documentLabel("pan_card")).toBe("PAN Card");
    expect(documentLabel("degree_certificate")).toBe("degree certificate");
  });
  it("locks only the fields that still show what the document showed", () => {
    expect(Object.keys(lockedRows([row("pan_number", true), row("ifsc_code", false)]))).toEqual(["pan_number"]);
  });
});

describe("how numbers are typed", () => {
  it("cleans what is typed and knows when a number is complete", () => {
    expect(NUMBER_RULES.pan_number.clean("abcde-1234f")).toBe("ABCDE1234F");
    expect(NUMBER_RULES.aadhaar_number.clean("1234 5678 9012")).toBe("123456789012");
    expect([NUMBER_RULES.pan_number.isComplete("ABCDE1234F"), NUMBER_RULES.pan_number.isComplete("ABCDE1234")]).toEqual([true, false]);
    expect([8, 9, 18, 19].map(length => NUMBER_RULES.account_number.isComplete("1".repeat(length)))).toEqual([false, true, true, false]);
  });
});
