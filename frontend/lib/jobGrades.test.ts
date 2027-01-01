import { describe, expect, it } from "vitest";
import type { JobTemplate } from "@/types/orgStructure";
import { GRADES, gradeTemplates, isGrade, templateGrade, templateLabel } from "./jobGrades";

const job = (id: string, name: string, band: string, is_active = true): JobTemplate => ({ id, name, band, is_active });
const jobs = [job("old", "SAP Architect", "L5"), job("d", "Job Template D1", "D1"), job("off", "Unused", "B1", false), job("a", "Trainee", "A1")];

describe("the grade structure", () => {
  it("has three grades in A, two in B and C, and one in D", () => {
    expect(GRADES).toEqual(["A1", "A2", "A3", "B1", "B2", "C1", "C2", "D1"]);
    expect(["L3", "A4", "", "a1"].filter(isGrade)).toEqual([]);
  });

  it("offers only active templates with a grade of the structure, in its order", () => {
    expect(gradeTemplates(jobs).map(({ id }) => id)).toEqual(["a", "d"]);
    expect([templateGrade(jobs, "d"), templateGrade(jobs, "old"), templateGrade(jobs, ""), templateGrade(jobs, null)]).toEqual(["D1", null, null, null]);
    expect(jobs.slice(1, 2).concat(jobs.slice(3)).map(templateLabel)).toEqual(["Job Template D1", "Trainee · A1"]);
  });
});
