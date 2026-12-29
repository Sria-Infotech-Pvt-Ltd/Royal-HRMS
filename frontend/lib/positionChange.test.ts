import { describe, expect, it } from "vitest";
import {
  NEWEST_FIRST, NO_FILTERS, draftPayload, effectiveDateLimits, missingFields, nextSort, positionChangesUrl, seatOptions, shiftDate, valuesFromDraft, withEdit,
} from "./positionChange";
import type { PositionChangeFormData, PositionChangeSeat } from "@/types/positionChange";

const seat = (over: Partial<PositionChangeSeat>): PositionChangeSeat => ({
  id: "seat-1", title: "Senior Engineer", seat_name: "Senior Engineer 2", grade: "L3", org_unit_id: "unit-1", org_unit_name: "Platform", can_manage_team: false, ...over,
});
const SEATS = [seat({}), seat({ id: "seat-2", title: "Team Lead", org_unit_id: "unit-2", org_unit_name: "Support", can_manage_team: true })];
const EMPTY = valuesFromDraft(null);

describe("the list address", () => {
  it("carries the scope, the order, the page and only the filters that are set", () => {
    const query = new URLSearchParams(positionChangesUrl("approvals", { ...NO_FILTERS, status: "pending_hr", search: "  asha " }, NEWEST_FIRST, 2).split("?")[1]);
    expect(Object.fromEntries(query)).toEqual({ scope: "approvals", page: "2", page_size: "20", sort: "-submitted_at", status: "pending_hr", search: "asha" });
  });

  it("turns the order round on a second click and starts dates with the newest", () => {
    expect(nextSort(NEWEST_FIRST, "submitted_at")).toEqual({ field: "submitted_at", isDescending: false });
    expect(nextSort(NEWEST_FIRST, "employee")).toEqual({ field: "employee", isDescending: false });
    expect(nextSort({ field: "employee", isDescending: false }, "effective_date")).toEqual({ field: "effective_date", isDescending: true });
  });
});

describe("the effective date", () => {
  // Only the fields effectiveDateLimits reads.
  const form = (since: string | null) => ({ max_backdate_days: 90, max_days_ahead: 365, current_position_since: since }) as PositionChangeFormData;

  it("moves across months and years", () => {
    expect(shiftDate("2026-12-28", 5)).toBe("2027-01-02");
    expect(shiftDate("2026-03-01", -1)).toBe("2026-02-28");
  });

  it("stays inside the company's limits and after the start of the current position", () => {
    expect(effectiveDateLimits(form(null), "2026-12-28")).toEqual({ min: "2026-09-29", max: "2027-12-28" });
    expect(effectiveDateLimits(form("2020-01-01"), "2026-12-28").min).toBe("2026-09-29");
    expect(effectiveDateLimits(form("2026-12-01"), "2026-12-28").min).toBe("2026-12-02");
  });
});

describe("the form's values", () => {
  it("names every mandatory field that is empty, and the administrator's reason only when it is needed", () => {
    expect(Object.keys(missingFields(EMPTY, false))).toEqual(["new_position", "change_type", "effective_date", "reason"]);
    expect(Object.keys(missingFields({ ...EMPTY, reason: "   " }, true))).toContain("override_reason");
    expect(missingFields({ ...EMPTY, new_position: "seat-1", change_type: "promotion", effective_date: "2027-01-01", reason: "Ready" }, false)).toEqual({});
  });

  it("keeps the department and the position in step", () => {
    const chosen = withEdit(EMPTY, "new_position", "seat-1", SEATS);
    expect(chosen.new_org_unit).toBe("unit-1");
    expect(withEdit(chosen, "new_org_unit", "unit-2", SEATS)).toMatchObject({ new_org_unit: "unit-2", new_position: "" });
    expect(withEdit(chosen, "new_org_unit", "unit-1", SEATS).new_position).toBe("seat-1");
  });

  it("clears the reporting manager when the new position manages a team", () => {
    expect(withEdit({ ...EMPTY, new_reporting_manager: "person-1" }, "new_position", "seat-2", SEATS).new_reporting_manager).toBe("");
    expect(withEdit({ ...EMPTY, new_reporting_manager: "person-1" }, "new_position", "seat-1", SEATS).new_reporting_manager).toBe("person-1");
  });

  it("sends nothing chosen as null and trims what was typed", () => {
    expect(draftPayload("10000001", { ...EMPTY, reason: "  Ready  " })).toMatchObject({
      employee: "10000001", new_position: null, new_org_unit: null, new_reporting_manager: null, effective_date: null, change_type: "", reason: "Ready",
    });
  });

  it("offers the positions of the chosen department, or every one with its department", () => {
    expect(seatOptions(SEATS, "unit-1")).toEqual([{ value: "seat-1", label: "Senior Engineer · L3" }]);
    expect(seatOptions(SEATS, "").map(option => option.label)).toEqual(["Senior Engineer · L3 · Platform", "Team Lead · L3 · Support"]);
  });
});
