// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { formatDate } from "@/lib/formatDate";
import { isoDateFromToday } from "@/lib/requirementDates";
import type { RequirementSetting } from "@/types/attendanceRequirements";
const PEOPLE = [{ id: "u1", name: "Meera Nair", code: "E001" }];
vi.mock("@/hooks/useFetch", () => ({ useFetch: (url: string | null) => ({ data: url?.includes("/employees/") ? PEOPLE : null, loading: false, error: null, status: null, refetch: vi.fn() }) }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast: vi.fn() }) }));

import RequirementsSettingsTab from "./RequirementsSettingsTab";

afterEach(cleanup);

const PHOTO: RequirementSetting = { key: "profile_photo", label: "Profile photo", mode: "off", blockFrom: null, deadline: null, appliesToCount: 40, unmetCount: 12 };
const GEO: RequirementSetting = { key: "smart_geo_ready", label: "Smart Geo ready", mode: "off", blockFrom: null, deadline: null, appliesToCount: 5, unmetCount: 2 };

function show(items = [PHOTO], save = vi.fn().mockResolvedValue(true), notGated: string[] = []) {
  const settings = { items, notGated, canEdit: true, canWaive: true, loading: false, error: null, status: null, isSaving: false, save, refetch: vi.fn() };
  render(<RequirementsSettingsTab settings={settings} />);
  return save;
}

describe("RequirementsSettingsTab", () => {
  it("shows who each requirement applies to and how many are missing", () => {
    show();
    expect(screen.getByText("Applies to 40, missing 12")).toBeTruthy();
  });

  it("asks first, saying people cannot clock in but can clock out, before switching a requirement to Block", () => {
    const save = show();
    const date = isoDateFromToday(5);
    fireEvent.change(screen.getByLabelText("When missing"), { target: { value: "block" } });
    fireEvent.change(screen.getByLabelText("Pause attendance from"), { target: { value: date } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(save).not.toHaveBeenCalled();
    expect(screen.getByText(new RegExp(`12 people are currently missing Profile photo. From ${formatDate(date)} they cannot clock in online`))).toBeTruthy();
    expect(screen.getByText(/Clock-out is always allowed/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Save and pause attendance" }));
    expect(save).toHaveBeenCalledWith([{ key: "profile_photo", mode: "block", blockFrom: date, deadline: null }]);
  });

  it("the earliest pause date is today + 3 days, and an earlier one cannot be saved", () => {
    show();
    fireEvent.change(screen.getByLabelText("When missing"), { target: { value: "block" } });
    const input = screen.getByLabelText("Pause attendance from") as HTMLInputElement;
    expect(input.min).toBe(isoDateFromToday(3));
    fireEvent.change(input, { target: { value: isoDateFromToday(1) } });
    expect((screen.getByRole("button", { name: "Save changes" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("saves Warn straight away, without the pause confirmation", () => {
    const save = show();
    fireEvent.change(screen.getByLabelText("When missing"), { target: { value: "warn" } });
    fireEvent.change(screen.getByLabelText("Finish by"), { target: { value: "2027-01-05" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(save).toHaveBeenCalledWith([{ key: "profile_photo", mode: "warn", blockFrom: null, deadline: "2027-01-05" }]);
  });

  it("will not save Block without a pause date", () => {
    show();
    fireEvent.change(screen.getByLabelText("When missing"), { target: { value: "block" } });
    expect((screen.getByRole("button", { name: "Save changes" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("offers no Block for the Smart Geo location-consent row, and says why", () => {
    show([GEO]);
    const options = within(screen.getByLabelText("When missing")).getAllByRole("option").map(option => (option as HTMLOptionElement).value);
    expect(options).toEqual(["off", "warn"]);
    expect(screen.getByText("Location consent cannot be required to mark attendance")).toBeTruthy();
  });

  it("lists what the rules never block", () => {
    show([PHOTO], undefined, ["Clock-out", "Leave requests"]);
    expect(screen.getByText(/Not blocked by these rules: Clock-out, Leave requests/)).toBeTruthy();
  });

  it("marks a requirement HR created as Custom with Edit and Archive; the built-in ones have neither", () => {
    const custom: RequirementSetting = { ...PHOTO, key: "custom_1", label: "Safety briefing", isCustom: true, id: "abc", statement: "I have read it.", scope: {} };
    show([PHOTO, custom]);
    expect(screen.getAllByText("Custom")).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: /Edit/ })).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: /Archive/ })).toHaveLength(1);
  });

  it("Add requirement opens the form, which cannot be created without a name and a statement", () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: /Add requirement/ }));
    expect(screen.getByText("New requirement")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Create" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Safety briefing" } });
    fireEvent.change(screen.getByLabelText("What the employee confirms"), { target: { value: "I have read the site safety briefing." } });
    expect((screen.getByRole("button", { name: "Create" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("narrows a requirement to named employees picked from a searchable dropdown", () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: /Add requirement/ }));
    fireEvent.click(screen.getByText("Everyone"));
    fireEvent.click(screen.getByRole("checkbox", { name: /Meera Nair/ }));
    expect(screen.getByText("1 selected")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Remove Meera Nair" })).toBeTruthy();
  });
});
