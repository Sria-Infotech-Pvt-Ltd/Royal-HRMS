// Gender and salutation from the name: clear names fill in, doubtful ones stay empty, and what HR chose is never replaced.
import { describe, expect, it } from "vitest";
import { NOTHING_CHOSEN, choiceFromSaved, genderFromName, titleValues } from "./nameGender";
import { FEMALE_NAMES, MALE_NAMES, UNCLEAR_NAMES } from "./nameGenderNames";

describe("genderFromName", () => {
  it.each([
    ["Ravi", "", "Kumar", "male"], ["RAHUL", "", "Sharma", "male"], ["Sai Krishna", "", "Reddy", "male"], ["Venkateshwar", "", "Rao", "male"],
    ["Rahul", "Ramesh", "Patil", "male"], ["Nageswar", "", "Rao", "male"], ["Mohammed", "", "Irfan", "male"], ["K. Suresh", "", "Babu", "male"],
    ["Priya", "", "Kumar", "female"], ["Lakshmi", "", "Rao", "female"], ["Sai Priya", "", "Reddy", "female"], ["Venkata Lakshmi", "", "Rao", "female"],
    ["Dhanavathi", "", "Naik", "female"], ["Yellamma", "", "Goud", "female"], ["Harpreet", "", "Kaur", "female"], ["Kiran", "", "Kumari", "female"],
    ["Kiran", "Kumar", "Reddy", "male"],
  ])("%s %s %s is usually %s", (first, middle, last, gender) => {
    expect(genderFromName(first, middle, last)).toBe(gender);
  });

  it.each([
    ["Kiran", "", "Reddy"], ["Jyoti", "Ramesh", "Patil"], ["Siva Lakshmi", "", "Rao"], ["Vijaya", "Bhaskar", "Reddy"], ["Lakshmi", "", "Prasad"],
    ["Durga", "Prasad", "Rao"], ["Subramani", "", "Iyer"], ["Shaik", "", "Rehana"], ["Xyzzy", "", "Qwerty"], ["K", "", "Rao"], ["", "", "Kumari"], ["", "", ""], ["రవి", "", ""],
  ])("%s %s %s is left for HR to choose", (first, middle, last) => {
    const expected = first === "" && last === "Kumari" ? "female" : null;
    expect(genderFromName(first, middle, last)).toBe(expected);
  });

  it("has no name in two lists", () => {
    for (const name of UNCLEAR_NAMES) expect(MALE_NAMES.has(name) || FEMALE_NAMES.has(name), name).toBe(false);
    for (const name of MALE_NAMES) expect(FEMALE_NAMES.has(name), name).toBe(false);
  });
});

describe("titleValues", () => {
  it("fills in both fields from the name", () => {
    expect(titleValues(NOTHING_CHOSEN, "male")).toEqual({ gender: "male", salutation: "Mr." });
    expect(titleValues(NOTHING_CHOSEN, "female")).toEqual({ gender: "female", salutation: "Ms." });
    expect(titleValues(NOTHING_CHOSEN, null)).toEqual({ gender: "", salutation: "" });
  });

  it("lets a choice in one field fill in the other", () => {
    expect(titleValues({ gender: "female", salutation: null }, "male")).toEqual({ gender: "female", salutation: "Ms." });
    expect(titleValues({ gender: null, salutation: "Mrs." }, null)).toEqual({ gender: "female", salutation: "Mrs." });
    expect(titleValues({ gender: null, salutation: "Dr." }, "male")).toEqual({ gender: "male", salutation: "Dr." });
    expect(titleValues({ gender: "other", salutation: null }, "male")).toEqual({ gender: "other", salutation: "" });
  });

  it("keeps a field that was cleared on purpose empty", () => {
    expect(titleValues({ gender: null, salutation: "" }, "male")).toEqual({ gender: "male", salutation: "" });
    expect(titleValues({ gender: "", salutation: null }, "male")).toEqual({ gender: "", salutation: "" });
  });
});

describe("choiceFromSaved", () => {
  it("keeps following the name when the draft holds just what the name gives", () => {
    expect(choiceFromSaved({ gender: "male", salutation: "Mr." }, "male")).toEqual(NOTHING_CHOSEN);
    expect(choiceFromSaved({ gender: "", salutation: "" }, "female")).toEqual(NOTHING_CHOSEN);
  });

  it("treats anything else as chosen, so opening a draft never changes it", () => {
    for (const saved of [{ gender: "female", salutation: "Mr." }, { gender: "female", salutation: "Dr." }, { gender: "other", salutation: "" }, { gender: "male", salutation: "Mrs." }]) {
      const shown = titleValues(choiceFromSaved(saved, "male"), "male");
      expect(shown.gender).toBe(saved.gender);
      if (saved.salutation) expect(shown.salutation).toBe(saved.salutation);
    }
  });
});
