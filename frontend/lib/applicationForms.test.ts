import { describe, expect, it } from "vitest";
import {
  applicationUrl, carryOverAnswers, fieldKeyFromLabel, fromLocalInput, moveField, newCustomField,
  qrDataUrl, qrFileName, resumeError, toLocalInput, toPublicFields, validateAnswers,
  type FormField, type PublicField,
} from "./applicationForms";

const MB = 1024 * 1024;

function field(p: Partial<PublicField> & Pick<PublicField, "key" | "type">): PublicField {
  return { label: p.key, required: false, help_text: "", options: [], max_length: null, min: null, max: null, ...p };
}

const FIELDS: PublicField[] = [
  field({ key: "full_name", type: "text", label: "Full name", required: true, max_length: 200 }),
  field({ key: "email", type: "email", label: "Email", required: true }),
  field({ key: "phone", type: "phone", label: "Mobile", required: true }),
  field({ key: "resume", type: "file", label: "Resume" }),
  field({ key: "experience", type: "number", label: "Experience", min: 0, max: 60 }),
  field({ key: "shift", type: "dropdown", label: "Shift", options: ["Day", "Night"] }),
  field({ key: "consent", type: "checkbox", label: "I agree", required: true }),
];

const file = (name: string, size: number) => {
  const f = new File(["x"], name);
  Object.defineProperty(f, "size", { value: size });
  return f;
};

describe("fieldKeyFromLabel", () => {
  it("builds unique snake_case keys", () => {
    expect(fieldKeyFromLabel("Preferred Shift", [])).toBe("preferred_shift");
    expect(fieldKeyFromLabel("Preferred Shift", ["preferred_shift"])).toBe("preferred_shift_2");
    expect(fieldKeyFromLabel("2 wheeler?", [])).toBe("field_2_wheeler");
    expect(fieldKeyFromLabel("!!!", [])).toBe("field");
  });
});

describe("editor helpers", () => {
  it("creates custom fields with sensible defaults and reorders", () => {
    const dd = newCustomField("Shift", "dropdown", []);
    expect(dd).toMatchObject({ key: "shift", standard: false, visible: true, required: false, options: ["Option 1"] });
    const a = newCustomField("A", "text", []);
    const b = newCustomField("B", "text", ["a"]);
    expect(moveField([a, b], 1, -1).map(f => f.key)).toEqual(["b", "a"]);
    expect(moveField([a, b], 0, -1)).toEqual([a, b]);
    expect(newCustomField("Skills", "multiselect", []).options).toEqual(["Option 1"]);
  });

  it("previews only visible fields", () => {
    const hidden: FormField = { ...newCustomField("Hidden", "text", []), visible: false };
    expect(toPublicFields([newCustomField("Shown", "text", []), hidden]).map(f => f.key)).toEqual(["shown"]);
  });
});

describe("validateAnswers", () => {
  const ok = { full_name: "Asha Rao", email: "asha@example.com", phone: "+91 98765 43210", consent: true };

  it("accepts a complete application", () => {
    expect(validateAnswers(FIELDS, ok, null, 5 * MB)).toEqual({});
  });

  it("flags mandatory and malformed answers", () => {
    const errs = validateAnswers(FIELDS, {
      full_name: "R2D2", email: "nope", phone: "123", experience: "99", shift: "Evening", consent: false,
    }, null, 5 * MB);
    expect(Object.keys(errs).sort()).toEqual(["consent", "email", "experience", "full_name", "phone", "shift"]);
  });

  it("checks the resume's type and size", () => {
    expect(resumeError(file("cv.exe", 10), 5 * MB)).toMatch(/PDF, DOC or DOCX/);
    expect(resumeError(file("cv.pdf", 6 * MB), 5 * MB)).toMatch(/5 MB/);
    expect(resumeError(file("CV.DOCX", 1000), 5 * MB)).toBe("");
    expect(validateAnswers(FIELDS, ok, file("cv.png", 10), 5 * MB).resume).toBeTruthy();
  });

  it("checks multi-select choices", () => {
    const skills = field({ key: "skills", type: "multiselect", label: "Skills", options: ["Java", "React"], required: true });
    const fields = [...FIELDS, skills];
    expect(validateAnswers(fields, { ...ok, skills: ["Java", "React"] }, null, 5 * MB)).toEqual({});
    expect(validateAnswers(fields, { ...ok, skills: [] }, null, 5 * MB).skills).toMatch(/at least one/);
    expect(validateAnswers(fields, ok, null, 5 * MB).skills).toMatch(/at least one/);
    expect(validateAnswers(fields, { ...ok, skills: ["Java", "Cobol"] }, null, 5 * MB).skills).toMatch(/listed options/);
    expect(validateAnswers([...FIELDS, { ...skills, required: false }], ok, null, 5 * MB)).toEqual({});
  });
});

describe("carryOverAnswers", () => {
  it("keeps answers whose field still exists and still accepts them", () => {
    const next = [FIELDS[0], field({ key: "shift", type: "dropdown", options: ["Night"] }), FIELDS[6]];
    expect(carryOverAnswers({ full_name: "Asha", email: "a@b.co", shift: "Day", consent: true }, next))
      .toEqual({ full_name: "Asha", consent: true });
  });

  it("keeps the multi-select choices that are still options", () => {
    const next = [field({ key: "skills", type: "multiselect", options: ["React", "SQL"] })];
    expect(carryOverAnswers({ skills: ["Java", "React"] }, next)).toEqual({ skills: ["React"] });
    expect(carryOverAnswers({ skills: ["Java"] }, next)).toEqual({});
    expect(carryOverAnswers({ skills: ["React"] }, [field({ key: "skills", type: "text" })])).toEqual({});
  });
});

describe("links and QR", () => {
  it("builds the public URL and a safe file name", () => {
    expect(applicationUrl("https://hr.example.com/", "/apply/ACME/tok")).toBe("https://hr.example.com/apply/ACME/tok");
    expect(qrFileName("Sales Executive", "Pune / East")).toBe("apply-sales-executive-pune-east-qr.png");
  });

  it("generates a PNG QR code locally", async () => {
    const url = await qrDataUrl("https://hr.example.com/apply/ACME/abc123");
    expect(url.startsWith("data:image/png;base64,")).toBe(true);
    expect(url.length).toBeGreaterThan(500);
  });

  it("round-trips datetime-local values", () => {
    const iso = fromLocalInput("2030-01-15T09:30");
    expect(iso).not.toBeNull();
    expect(toLocalInput(iso)).toBe("2030-01-15T09:30");
    expect(fromLocalInput("")).toBeNull();
  });
});
