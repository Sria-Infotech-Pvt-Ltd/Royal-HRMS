import { describe, expect, it } from "vitest";
import { actionDisplayName, specificPermissionLabel } from "./_data";

describe("permission action labels", () => {
  it("shows the separation terminate permission as Initiate Employee Termination", () => {
    expect(actionDisplayName("separation", "terminate")).toBe("Initiate Employee Termination");
    expect(specificPermissionLabel("separation", "terminate")).toBe("Initiate Employee Termination");
  });

  it("leaves every other action label as before", () => {
    expect(actionDisplayName("employees", "view")).toBe("View");
    expect(actionDisplayName("attendance", "view_all")).toBe("View all (company-wide)");
    expect(actionDisplayName("separation", "approve")).toBe("Approve");
    expect(specificPermissionLabel("roles", "terminate")).toBeUndefined();
  });
});
