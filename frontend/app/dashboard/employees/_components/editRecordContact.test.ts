import { describe, expect, it } from "vitest";
import { buildContactChanges, type ContactDraft } from "./editRecordContact";

const SAVED: ContactDraft = { loginEmail: "pat@example.test", personalEmail: "pat.home@example.test", workEmail: "", mobileNumber: "+91 98765 43210" };
const typed = (patch: Partial<ContactDraft>): ContactDraft => ({ ...SAVED, ...patch });

describe("buildContactChanges", () => {
  it("sends nothing for a role that cannot edit, whatever was typed", () => {
    expect(buildContactChanges(typed({ loginEmail: "other@example.test", mobileNumber: "9000000000" }), SAVED, false, true)).toEqual({});
  });

  it("sends nothing when nothing changed, even if the case or the mobile is written differently", () => {
    expect(buildContactChanges(typed({ loginEmail: "PAT@example.test", mobileNumber: "+91 9876543210" }), SAVED, true, false)).toEqual({});
  });

  it("sends a changed mobile alone", () => {
    expect(buildContactChanges(typed({ mobileNumber: "+91 9876511111" }), SAVED, true, false)).toEqual({ phone: "+91 9876511111" });
  });

  it("sends a changed Login ID with the confirmation as ticked, and no other address", () => {
    const draft = typed({ loginEmail: "fixed@example.test" });
    expect(buildContactChanges(draft, SAVED, true, false)).toEqual({ email: "fixed@example.test", confirm_login_email_change: false });
    expect(buildContactChanges(draft, SAVED, true, true)).toEqual({ email: "fixed@example.test", confirm_login_email_change: true });
  });

  it("sends a changed personal or work email without touching the Login ID, and can clear one", () => {
    expect(buildContactChanges(typed({ personalEmail: " new.home@example.test " }), SAVED, true, false)).toEqual({ personal_email: "new.home@example.test" });
    expect(buildContactChanges(typed({ workEmail: "pat@company.test" }), SAVED, true, false)).toEqual({ work_email: "pat@company.test" });
    expect(buildContactChanges(typed({ personalEmail: "" }), SAVED, true, false)).toEqual({ personal_email: "" });
  });

  it("still sends a blank mobile so the server can explain it is required", () => {
    expect(buildContactChanges(typed({ mobileNumber: "" }), SAVED, true, false)).toEqual({ phone: "" });
  });
});
