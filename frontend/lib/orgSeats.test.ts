import { describe, expect, it } from "vitest";
import { unitMoveOptions } from "./orgMove";
import { isSeatFree } from "./orgSeats";

describe("a seat kept for somebody whose account is disabled", () => {
  it("is not free, although nobody is shown in it", () => {
    expect(isSeatFree({ holder: null })).toBe(true);
    expect(isSeatFree({ holder: null, is_seat_kept: false })).toBe(true);
    expect(isSeatFree({ holder: null, is_seat_kept: true })).toBe(false);
    expect(isSeatFree({ holder: "u-1" })).toBe(false);
  });

  it("is not counted as a vacancy when people are moved", () => {
    const units = [{ id: "a", name: "A", is_active: true }, { id: "b", name: "B", is_active: true }];
    const seats = [{ org_unit: "b", is_active: true, holder: null, is_seat_kept: true }, { org_unit: "b", is_active: true, holder: null }];
    expect(unitMoveOptions(units, seats, "a")).toEqual([{ value: "b", label: "B", vacant: 1 }]);
  });
});
