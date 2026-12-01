import { describe, expect, it } from "vitest";
import { moduleForPath } from "./modules";
import { buildNav, isSection, type NavItem } from "./navConfig";
import { goalBadge, previewAchievement, stageBadge, total } from "./performance";

const ids = (perms: string[], modules?: string[]) =>
  buildNav(perms, modules).filter(e => !isSection(e)).map(e => (e as NavItem).id);

describe("performance and appraisal modules", () => {
  it("maps each area to its own module", () => {
    expect(moduleForPath("/dashboard/performance")).toBe("performance");
    expect(moduleForPath("/dashboard/my-performance")).toBe("performance");
    expect(moduleForPath("/dashboard/appraisals")).toBe("appraisal");
    expect(moduleForPath("/dashboard/my-appraisals/abc")).toBe("appraisal");
  });

  it("shows only the areas of enabled modules", () => {
    const hr = ["performance.view", "performance.manage_cycles"];
    expect(ids(hr, ["performance"])).toEqual(expect.arrayContaining(["performance", "my-performance"]));
    expect(ids(hr, ["performance"])).not.toContain("appraisals");
    expect(ids(hr, ["performance"])).not.toContain("my-appraisals");
    expect(ids(hr, ["appraisal"])).toEqual(expect.arrayContaining(["appraisals", "my-appraisals"]));
    expect(ids(hr, ["appraisal"])).not.toContain("performance");
    expect(ids(hr, [])).not.toEqual(expect.arrayContaining(["performance"]));
    expect(ids(hr, [])).not.toContain("my-appraisals");
  });

  it("hides HR areas from employees without permissions but keeps self-service", () => {
    const nav = ids([], ["performance", "appraisal"]);
    expect(nav).toEqual(expect.arrayContaining(["my-performance", "my-appraisals"]));
    expect(nav).not.toContain("performance");
    expect(nav).not.toContain("appraisals");
  });

  it("helpers", () => {
    expect(total(["60", "40"])).toBe(100);
    expect(total(["33.33", "33.33", "33.34"])).toBe(100);
    expect(stageBadge("acknowledged")).toBe("badge-success");
    expect(goalBadge("overdue")).toBe("badge-error");
  });
});

describe("goal achievement preview (mirrors the backend)", () => {
  it("numeric: progress capped at 100, achievement uncapped", () => {
    expect(previewAchievement("numeric", "10", "5")).toEqual({ achievement: 50, progress: 50 });
    expect(previewAchievement("numeric", "10", "12")).toEqual({ achievement: 120, progress: 100 });
    expect(previewAchievement("numeric", "3", "1")).toEqual({ achievement: 33.33, progress: 33.33 });
  });
  it("no target, empty or invalid input gives no preview", () => {
    expect(previewAchievement("numeric", "0", "5")).toEqual({ achievement: null, progress: null });
    expect(previewAchievement("numeric", null, "5")).toEqual({ achievement: null, progress: null });
    expect(previewAchievement("numeric", "10", "")).toEqual({ achievement: null, progress: null });
    expect(previewAchievement("numeric", "10", "abc")).toEqual({ achievement: null, progress: null });
  });
  it("milestone and yes/no use the progress itself", () => {
    expect(previewAchievement("milestone", null, "40")).toEqual({ achievement: 40, progress: 40 });
    expect(previewAchievement("yes_no", null, "100")).toEqual({ achievement: 100, progress: 100 });
  });
});
