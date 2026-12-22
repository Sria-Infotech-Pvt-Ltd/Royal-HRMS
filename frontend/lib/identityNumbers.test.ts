import { describe, expect, it } from "vitest";
import type { OnboardingFieldConfig } from "@/types/onboardingFieldConfig";
import { aadhaarFromCustomFields, identityNumberLine, maskAadhaar } from "./identityNumbers";

const field = (field_key: string, label: string, extra: Partial<OnboardingFieldConfig> = {}): OnboardingFieldConfig => ({
  field_key, label, field_type: "text", options: [], allow_multiple: false, step: 0, order: 1,
  visible: true, required: false, is_custom: true, is_locked: false, updated_at: "", ...extra,
} as OnboardingFieldConfig);

describe("maskAadhaar", () => {
  it("shows only the last four digits", () => {
    expect(maskAadhaar("1234 5678 9012")).toBe("XXXX XXXX 9012");
    expect(maskAadhaar("1234-5678-9012")).toBe("XXXX XXXX 9012");
    expect(maskAadhaar("123456789012")).toBe("XXXX XXXX 9012");
  });
  it("returns empty for missing or too-short values", () => {
    expect(maskAadhaar("")).toBe("");
    expect(maskAadhaar(null)).toBe("");
    expect(maskAadhaar("12")).toBe("");
  });
});

describe("identityNumberLine", () => {
  const fields = [field("cf_aadhaar_no", "Aadhaar Number"), field("cf_name_aadhaar", "Name as per Aadhaar")];

  it("PAN from the profile, or Not provided", () => {
    expect(identityNumberLine("pan_card", { pan_number: "ABCDE1234F" }, [])).toBe("PAN: ABCDE1234F");
    expect(identityNumberLine("pan_card", { pan_number: "" }, [])).toBe("PAN: Not provided");
    expect(identityNumberLine("pan_card", null, [])).toBe("PAN: Not provided");
  });

  it("Aadhaar from a custom onboarding field, always masked", () => {
    const profile = { custom_field_values: { cf_aadhaar_no: "1234 5678 9012", cf_name_aadhaar: "A Person" } };
    expect(identityNumberLine("aadhaar_card", profile, fields)).toBe("Aadhaar: XXXX XXXX 9012");
  });

  it("Aadhaar Not provided when no field or value exists; the name field is never used", () => {
    expect(identityNumberLine("aadhaar_card", { custom_field_values: {} }, fields)).toBe("Aadhaar: Not provided");
    expect(identityNumberLine("aadhaar_card", { custom_field_values: { cf_name_aadhaar: "A Person" } }, fields))
      .toBe("Aadhaar: Not provided");
    expect(identityNumberLine("aadhaar_card", { custom_field_values: { x: "1234 5678 9012" } }, [])).toBe("Aadhaar: Not provided");
  });

  it("other documents get no line", () => {
    expect(identityNumberLine("degree_certificate", { pan_number: "ABCDE1234F" }, fields)).toBeNull();
  });

  it("ignores built-in and file fields", () => {
    const values = { aadhaar_doc: "123456789012" };
    expect(aadhaarFromCustomFields(values, [field("aadhaar_doc", "Aadhaar", { field_type: "file" })])).toBe("");
    expect(aadhaarFromCustomFields(values, [field("aadhaar_doc", "Aadhaar", { is_custom: false })])).toBe("");
  });
});
