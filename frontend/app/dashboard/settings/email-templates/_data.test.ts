import { describe, expect, it } from "vitest";
import {
  categoriesFrom, categoryCode, categoryError, categoryLabel, categoryLock, findCategory, matchesCategory,
  type ApiTemplateCategory,
} from "./_data";

const cat = (id: number, name: string, over: Partial<ApiTemplateCategory> = {}): ApiTemplateCategory =>
  ({ id, name, display_name: name.replace(/_/g, " "), is_builtin: false, template_count: 0, ...over } as ApiTemplateCategory);

const CATS = [
  cat(1, "notification", { display_name: "Notification", is_builtin: true }),
  cat(2, "birthday_wishes", { display_name: "Birthday Wishes" }),
];

describe("categoriesFrom", () => {
  it("reads the paginated envelope", () => {
    expect(categoriesFrom({ data: { count: 2, results: CATS } })).toEqual(CATS);
  });
  it("reads a plain array", () => {
    expect(categoriesFrom({ data: CATS })).toEqual(CATS);
    expect(categoriesFrom(CATS)).toEqual(CATS);
  });
  it("returns [] for anything else", () => {
    expect(categoriesFrom(undefined)).toEqual([]);
    expect(categoriesFrom({ data: { results: null } })).toEqual([]);
  });
});

describe("categoryLabel", () => {
  it("shows the display name, falling back to the code", () => {
    expect(categoryLabel(CATS[1])).toBe("Birthday Wishes");
    expect(categoryLabel(cat(3, "plain_code", { display_name: "" }))).toBe("plain_code");
  });
});

describe("categoryCode", () => {
  it("builds a valid permanent code from the name", () => {
    expect(categoryCode("Birthday Wishes")).toBe("birthday_wishes");
    expect(categoryCode("  Pay-Slip  2026 ")).toBe("payslip_2026");
    expect(categoryCode("2026 Offers")).toBe("offers");
  });
  it("is empty when the name has no usable letters", () => {
    expect(categoryCode("१२३")).toBe("");
    expect(categoryCode("!!!")).toBe("");
  });
  it("never exceeds 50 characters or ends in an underscore", () => {
    const code = categoryCode("a".repeat(49) + " bcd");
    expect(code.length).toBeLessThanOrEqual(50);
    expect(code.endsWith("_")).toBe(false);
  });
});

describe("findCategory (duplicate check)", () => {
  it("matches the display name case- and space-insensitively", () => {
    expect(findCategory(CATS, "  birthday   WISHES ")?.id).toBe(2);
  });
  it("matches the code, or the code the name would produce", () => {
    expect(findCategory(CATS, "NOTIFICATION")?.id).toBe(1);
    expect(findCategory(CATS, "Birthday-Wishes")).toBeUndefined();
    expect(findCategory(CATS, "birthday_wishes")?.id).toBe(2);
  });
  it("finds nothing for new or empty text", () => {
    expect(findCategory(CATS, "Payroll")).toBeUndefined();
    expect(findCategory(CATS, "   ")).toBeUndefined();
  });
});

describe("matchesCategory", () => {
  it("filters by display name or code", () => {
    expect(matchesCategory(CATS[1], "wish")).toBe(true);
    expect(matchesCategory(CATS[1], "birthday_")).toBe(true);
    expect(matchesCategory(CATS[1], "payroll")).toBe(false);
    expect(matchesCategory(CATS[1], "")).toBe(true);
  });
});

describe("categoryLock", () => {
  it("protects built-in categories from rename and delete", () => {
    expect(categoryLock(CATS[0], "rename")).toMatch(/built-in/i);
    expect(categoryLock(CATS[0], "delete")).toMatch(/built-in/i);
  });
  it("blocks deleting a category that templates use, but allows renaming it", () => {
    const used = cat(4, "used", { template_count: 3 });
    expect(categoryLock(used, "delete")).toMatch(/3 templates use this category/);
    expect(categoryLock(used, "rename")).toBe("");
  });
  it("allows both for an unused custom category", () => {
    expect(categoryLock(CATS[1], "delete")).toBe("");
    expect(categoryLock(CATS[1], "rename")).toBe("");
  });
});

describe("categoryError", () => {
  it("prefers the server's message (clientApi's normalised shape)", () => {
    const err = { message: 'A category named "X" already exists.', status: 400, response: { data: { message: 'A category named "X" already exists.' } } };
    expect(categoryError(err, "fallback")).toBe('A category named "X" already exists.');
  });
  it("explains a bare 403", () => {
    const err = { message: "Request failed with status code 403", status: 403, response: { data: { message: "Request failed with status code 403" } } };
    expect(categoryError(err, "fallback")).toMatch(/permission/i);
  });
  it("explains a network failure", () => {
    const err = { message: "Network Error", status: 500, response: { data: { message: "Network Error" } } };
    expect(categoryError(err, "fallback")).toMatch(/reach the server/i);
  });
  it("falls back otherwise", () => {
    expect(categoryError({}, "fallback")).toBe("fallback");
  });
});
