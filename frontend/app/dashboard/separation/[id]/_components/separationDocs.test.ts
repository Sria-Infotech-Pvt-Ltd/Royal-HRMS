import { describe, expect, it } from "vitest";
import { docFileName, docTypeOptions, documentUploadBody } from "./separationDocs";

describe("separation documents", () => {
  it("sends the file as `file` with its document_type (backend field names)", () => {
    const file = new File(["%PDF"], "relieving.pdf", { type: "application/pdf" });
    const fd = documentUploadBody(file, "relieving_letter");
    expect(fd.get("file")).toBeInstanceOf(File);
    expect(fd.get("document_type")).toBe("relieving_letter");
    expect(fd.get("document")).toBeNull();
  });

  it("offers HR every type and the employee only their own kinds", () => {
    expect(docTypeOptions(true).map(o => o.value)).toEqual(
      ["relieving_letter", "experience_letter", "full_final_statement", "resignation_letter", "nda", "other"]);
    expect(docTypeOptions(false).map(o => o.value)).toEqual(["resignation_letter", "nda", "other"]);
  });

  it("reads the file name from a signed download URL", () => {
    expect(docFileName("https://res.example/raw/authenticated/s--x--/v1/t/separation_documents/Relieving%20Letter.pdf?_a=1"))
      .toBe("Relieving Letter.pdf");
    expect(docFileName(undefined)).toBe("");
  });
});
