// Company Code Config > Save Override is enabled by a changed value, or by moving the override in force to another date
// (same values from a new Effective From: e.g. back to the start of the payroll being run). A date alone without an
// override in force, or the reason alone, is not a change.
import { describe, expect, it } from "vitest";
import { EMPTY_PF_OVERRIDE, isRedated, overrideChanged, type PfDraft } from "@/hooks/useCompanyCodePf";
import type { CompanyCodePfConfig, PfOverride, SourcedValue } from "@/types/payrollCtc";

const sourced = <T,>(value: T): SourcedValue<T> => ({ value, source: "system_default" });

function config(override: Partial<PfOverride>, overrideFrom: string | null): CompanyCodePfConfig {
  return {
    branch: { id: "b1", name: "Kondapur Office", state: "Telangana" }, config_id: "c1", salary_structure: null,
    as_of: "2026-12-14", override: { ...EMPTY_PF_OVERRIDE, ...override }, override_effective_from: overrideFrom,
    override_reason: "",
    effective: {
      applicable: sourced(true), employee_rate: sourced("12"), employer_rate: sourced("12"),
      contribution_basis: sourced("statutory"), higher_wage_ceiling: sourced(null), wage_ceiling: sourced("25000"),
      pension_wage_ceiling: sourced("25000"), eps_rate: sourced("8.33"), edli_rate: sourced("0.5"),
      admin_rate: sourced("0.5"), employer_pf_in_ctc: sourced(true),
    },
    statutory_rule: null, scheduled: [], history: [], last_released_payroll_end: null,
  };
}

const draft = (override: Partial<PfOverride>, effectiveFrom: string, reason = ""): PfDraft =>
  ({ ...EMPTY_PF_OVERRIDE, ...override, effective_from: effectiveFrom, override_reason: reason });

describe("Save Override enabling", () => {
  const kondapur = config({ pf_applicability: "applicable", employer_pf_in_ctc: true }, "2026-12-14");

  it("is enabled by moving the override in force to an earlier date with the same values", () => {
    const moved = draft({ pf_applicability: "applicable", employer_pf_in_ctc: true }, "2026-11-25");
    expect(overrideChanged(moved, kondapur)).toBe(false);
    expect(isRedated(moved, kondapur)).toBe(true);
  });

  it("is not enabled by the same date, an empty date or the reason alone", () => {
    expect(isRedated(draft({ pf_applicability: "applicable", employer_pf_in_ctc: true }, "2026-12-14"), kondapur)).toBe(false);
    expect(isRedated(draft({ pf_applicability: "applicable", employer_pf_in_ctc: true }, "", "approval ref"), kondapur)).toBe(false);
  });

  it("needs a changed value when no override is in force", () => {
    const defaults = config({}, null);
    expect(isRedated(draft({}, "2026-11-25"), defaults)).toBe(false);
    expect(overrideChanged(draft({ employer_pf_in_ctc: false }, "2026-11-25"), defaults)).toBe(true);
  });
});
