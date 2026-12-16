import { describe, expect, it } from "vitest";
import { emptyNominee, isMinor, MAX_NOMINEES, nomineePayload, nomineeProblem, type NomineeRecord } from "./nomineeRecords";

const rec = (over: Partial<NomineeRecord> = {}): NomineeRecord => ({ ...emptyNominee(), full_name: "Asha", ...over });
const nextYear = new Date().getFullYear() + 1;

describe("nomineePayload", () => {
  it("drops fully empty rows, trims text, never sends the id", () => {
    const out = nomineePayload([emptyNominee(), rec({ id: 3, full_name: "  Asha ", phone: " 98765 43210 ", percentage: " " })]);
    expect(out).toHaveLength(1);
    expect(out[0]).not.toHaveProperty("id");
    expect(out[0]).toMatchObject({ full_name: "Asha", phone: "98765 43210", percentage: null, date_of_birth: null });
  });

  it("keeps the 'specify' text only for the Other type", () => {
    expect(nomineePayload([rec({ nomination_type: "pf", nomination_type_other: "x" })])[0].nomination_type_other).toBe("");
    expect(nomineePayload([rec({ nomination_type: "other", nomination_type_other: " Bonus " })])[0].nomination_type_other).toBe("Bonus");
  });
});

describe("nomineeProblem", () => {
  it("only the name is required; an empty list is fine unless required", () => {
    expect(nomineeProblem([])).toBeNull();
    expect(nomineeProblem([rec()])).toBeNull();
    expect(nomineeProblem([], true)).toBe("Please add at least one nominee.");
    expect(nomineeProblem([rec(), rec({ full_name: "", relationship: "son" })])).toBe("Nominee 2: Full name is required.");
  });

  it("checks optional fields only when given", () => {
    expect(nomineeProblem([rec({ date_of_birth: `${nextYear}-01-01` })])).toContain("cannot be in the future");
    expect(nomineeProblem([rec({ phone: "call me" })])).toContain("valid contact number");
    expect(nomineeProblem([rec({ guardian_phone: "12" })])).toContain("valid guardian contact number");
    for (const bad of ["0", "100.01", "33.333", "abc"]) {
      expect(nomineeProblem([rec({ percentage: bad })])).toContain("Nomination percentage");
    }
    expect(nomineeProblem([rec({ percentage: "33.33" }), rec({ full_name: "B", percentage: "100" })])).toBeNull();
  });

  it("no 100% total rule; same person allowed for another type, not the same one", () => {
    expect(nomineeProblem([rec({ percentage: "80", nomination_type: "pf" }), rec({ percentage: "80", nomination_type: "gratuity" })])).toBeNull();
    expect(nomineeProblem([rec({ nomination_type: "pf" }), rec({ full_name: "ASHA", nomination_type: "pf" })]))
      .toBe("Nominee 2: this nominee is already added for this nomination type.");
  });

  it(`allows at most ${MAX_NOMINEES}`, () => {
    expect(nomineeProblem(Array.from({ length: MAX_NOMINEES + 1 }, (_, i) => rec({ full_name: `N${i}` })))).toContain("at most 10");
  });
});

describe("isMinor", () => {
  const today = new Date(2026, 11, 16);
  it("is under 18 on the given day", () => {
    expect(isMinor("2008-12-17", today)).toBe(true);
    expect(isMinor("2008-12-16", today)).toBe(false);
    expect(isMinor(null, today)).toBe(false);
    expect(isMinor("bad", today)).toBe(false);
  });
});
