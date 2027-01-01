import { describe, expect, it } from "vitest";
import { SKILL_MAX_LENGTH, SKILL_MAX_TOTAL, addSkill, availableSuggestions, normalizeSkill, removeSkill, skillsFromText } from "./skillTags";

describe("normalizeSkill", () => {
  it("trims and collapses whitespace", () => {
    expect(normalizeSkill("  SAP   ABAP \n")).toBe("SAP ABAP");
  });
});

describe("addSkill", () => {
  it("adds a trimmed skill", () => {
    expect(addSkill(["Python"], "  Django ", [], "secondary")).toEqual({ skills: ["Python", "Django"], problem: null });
  });

  it("refuses an empty value and an over-long one", () => {
    expect(addSkill([], "   ", [], "secondary").problem?.message).toBe("A skill cannot be empty.");
    expect(addSkill([], "x".repeat(SKILL_MAX_LENGTH + 1), [], "secondary").problem?.params).toEqual({ count: SKILL_MAX_LENGTH });
  });

  it("refuses a duplicate ignoring case, in the same list or the other one", () => {
    const same = addSkill(["Python"], "python", [], "secondary");
    expect(same.skills).toEqual(["Python"]);
    expect(same.problem?.message).toBe("{skill} is already in this list.");
    expect(addSkill([], "GIT", ["Git"], "secondary").problem?.message).toBe("{skill} is already a secondary skill.");
    expect(addSkill([], "java", ["Java"], "primary").problem?.message).toBe("{skill} is already a primary skill.");
  });

  it("caps the total across both lists", () => {
    const primary = Array.from({ length: SKILL_MAX_TOTAL - 1 }, (_, index) => `Skill ${index}`);
    expect(addSkill(primary, "One more", ["Last"], "secondary").problem?.params).toEqual({ count: SKILL_MAX_TOTAL });
  });
});

describe("removeSkill and availableSuggestions", () => {
  it("removes one skill and hides suggestions already chosen in either list", () => {
    expect(removeSkill(["Python", "Java"], "Python")).toEqual(["Java"]);
    expect(availableSuggestions(["Python", "PySpark", "Pygame"], ["python"], ["PYGAME"])).toEqual(["PySpark"]);
  });
});

describe("skillsFromText", () => {
  it("splits the old free text and leaves out blanks, repeats and what is held already", () => {
    expect(skillsFromText("Python,  Django ; SQL\npython, , Git", ["GIT"])).toEqual(["Python", "Django", "SQL"]);
    expect(skillsFromText("", [])).toEqual([]);
  });
});
