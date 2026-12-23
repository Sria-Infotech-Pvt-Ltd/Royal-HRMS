import { describe, expect, it } from "vitest";
import { buildChanges, groupRules } from "./smartGeoRules";
import type { SmartGeoRule } from "@/types/smartGeoRules";

const base = { kind: "int", value: 5, default: 5, isChanged: false, min: 1, max: 9, choices: null } as const;
const a: SmartGeoRule = { ...base, name: "a", group: "Time rules", label: "A" };
const b: SmartGeoRule = { ...base, name: "b", group: "Push reminders", label: "B" };

describe("smart geo rules helpers", () => {
  it("puts Push reminders first and keeps the server order otherwise", () => {
    expect(groupRules([a, b]).map(item => item.group)).toEqual(["Push reminders", "Time rules"]);
  });
  it("sends numbers as numbers, ignores unchanged drafts and refuses a non-number", () => {
    expect(buildChanges([a, b], { a: "7", b: "5" })).toEqual({ a: 7 });
    expect(buildChanges([a], { a: "x" })).toBeNull();
    expect(buildChanges([a], { a: null })).toEqual({});
    expect(buildChanges([{ ...a, isChanged: true }], { a: null })).toEqual({ a: null });
  });
});
