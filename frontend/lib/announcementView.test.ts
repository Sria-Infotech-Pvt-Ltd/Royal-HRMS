import { describe, expect, it } from "vitest";
import {
  audienceLabel, categoryLabel, dashboardDateError, dashboardDateField, dashboardDateLabel, dashboardDatePayload, isoDay,
  viewState, type AnnouncementDetail,
} from "./announcementView";

const ann: AnnouncementDetail = {
  id: 7, title: "Company Anniversary", body: "Dear Team,\n\nWe are completing 10 years!\n- Cake\n- Lunch",
  category: "celebration", visibility: "branch", target_department_name: null, target_branch_name: "Suryapet",
  is_pinned: false, posted_by_name: "Jane Smith", posted_by_role: "HR Admin",
  created_at: "2026-10-27T10:00:00Z", updated_at: "2026-10-27T10:00:00Z",
};

describe("viewState", () => {
  it("shows loading until the full post arrives", () => {
    expect(viewState(null, true, null, null)).toEqual({ kind: "loading" });
  });

  it("shows the full post body (not a preview) once loaded", () => {
    const v = viewState(ann, false, null, null);
    expect(v.kind).toBe("ready");
    if (v.kind === "ready") expect(v.ann.body).toBe(ann.body);
  });

  it("treats 404 / 403 as unavailable and reveals nothing", () => {
    expect(viewState(null, false, "Not found.", 404)).toEqual({ kind: "unavailable" });
    expect(viewState(null, false, "Forbidden", 403)).toEqual({ kind: "unavailable" });
  });

  it("other failures show a retryable error", () => {
    expect(viewState(null, false, "Request failed.", 500))
      .toEqual({ kind: "error", message: "Couldn't load this announcement. Please try again." });
    expect(viewState(null, false, "Network Error", null).kind).toBe("error");
  });
});

describe("labels", () => {
  it("describes who the post is for", () => {
    expect(audienceLabel(ann)).toBe("Branch: Suryapet");
    expect(audienceLabel({ visibility: "department", target_department_name: "HR", target_branch_name: null })).toBe("Department: HR");
    expect(audienceLabel({ visibility: "all", target_department_name: null, target_branch_name: null })).toBe("All employees");
  });

  it("capitalises the category", () => {
    expect(categoryLabel("celebration")).toBe("Celebration");
    expect(categoryLabel("")).toBe("");
  });
});

describe("dashboard visibility dates", () => {
  it("picks the field and label by category", () => {
    expect(dashboardDateField("event")).toBe("event_end_date");
    expect(dashboardDateField("celebration")).toBe("event_end_date");
    expect(dashboardDateField("general")).toBe("expiry_date");
    expect(dashboardDateField("policy")).toBe("expiry_date");
    expect(dashboardDateLabel("event")).toBe("Event End Date");
    expect(dashboardDateLabel("policy")).toBe("Show on Dashboard Until");
  });

  it("is optional and must not be before the posting date", () => {
    expect(dashboardDateError("", "event", "2026-11-01")).toBeUndefined();
    expect(dashboardDateError("2026-11-01", "event", "2026-11-01")).toBeUndefined();
    expect(dashboardDateError("2026-11-07", "general", "2026-11-01")).toBeUndefined();
    expect(dashboardDateError("2026-10-31", "event", "2026-11-01"))
      .toBe("Event End Date cannot be before the posting date.");
    expect(dashboardDateError("2026-10-31", "policy", "2026-11-01"))
      .toBe("Show on Dashboard Until cannot be before the posting date.");
    expect(dashboardDateError("07/11/2026", "event", "2026-11-01")).toBe("Enter a valid date.");
  });

  it("sends only the date that fits the category", () => {
    expect(dashboardDatePayload("2026-11-07", "event")).toEqual({ event_end_date: "2026-11-07", expiry_date: null });
    expect(dashboardDatePayload("2026-11-07", "general")).toEqual({ event_end_date: null, expiry_date: "2026-11-07" });
    expect(dashboardDatePayload("", "event")).toEqual({ event_end_date: null, expiry_date: null });
  });

  it("formats a local calendar day", () => {
    expect(isoDay(new Date(2026, 10, 7, 23, 59))).toBe("2026-11-07");
  });
});
