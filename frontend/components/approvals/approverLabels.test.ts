import { describe, expect, it } from "vitest";
import { optionLabel, personLine, stageLabels } from "./approverLabels";

describe("approver labels", () => {
  it("shows name, role, branch and department, leaving out what is blank", () => {
    expect(optionLabel({ full_name: "Asha Rao", role: "Delivery Manager", branch: "Kondapur", department: "Software Services" }))
      .toBe("Asha Rao — Delivery Manager · Kondapur · Software Services");
    expect(optionLabel({ full_name: "Asha Rao", role: "", branch: "", department: "" })).toBe("Asha Rao — No role set");
  });

  it("names a chosen person by name and role", () => {
    expect(personLine({ full_name: "Asha Rao", role: "HR Business Partner" })).toBe("Asha Rao — HR Business Partner");
  });

  it("calls L1 and L2 what the approval rule makes of them", () => {
    const rule = (l1_kind: string, l2_kind: string) => ({ l1: "", l2: "", l1_kind, l2_kind });
    expect(stageLabels(rule("reporting_manager", "next_manager"))).toEqual({ l1: "L1 approver", l2: "L2 approver" });
    expect(stageLabels(rule("hr", "department_head"))).toEqual({ l1: "L1 HR approver", l2: "L2 approver (department head)" });
    expect(stageLabels(rule("reporting_manager", "hr")).l2).toBe("L2 HR approver");
  });
});
