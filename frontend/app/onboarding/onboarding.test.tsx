// @vitest-environment jsdom
// Candidate onboarding portal: required markers (fields, documents, Face ID),
// settings-driven requirements, freshers, document check before continuing,
// Face ID statuses (and never failing open), backend-driven progress, draft
// save, jumping to the step submission rejected, and the returned-for-
// correction banner.
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), refresh: vi.fn() }));
vi.mock("@/lib/clientApi", () => ({ default: api, markIntentionalLogout: () => {}, refreshSession: api.refresh }));
const auth = vi.hoisted(() => ({ status: "draft" as string, saved: [] as string[] }));
vi.mock("@/lib/auth", () => ({
  getStoredUser: () => ({ onboarding_status: auth.status, email: "candidate@test.com" }),
  setOnboardingStatus: (s: string) => { auth.saved.push(s); },
  clearAuth: () => {},
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace: () => {}, push: () => {} }) }));
vi.mock("@/components/FaceRegistrationModal", () => ({ default: () => null }));
vi.mock("@/components/DocPreviewModal", () => ({ default: () => null }));

import OnboardingPage from "./page";
import { faceRegistrationUsable, isFresherValue } from "./_types";
import type { OnboardingFieldConfig } from "@/types/onboardingFieldConfig";
import type { DocumentTypeConfig } from "@/types/documentTypeConfig";

const field = (field_key: string, label: string, step: number, over: Partial<OnboardingFieldConfig> = {}): OnboardingFieldConfig => ({
  field_key, label, field_type: "text", options: [], allow_multiple: false, step, order: 0,
  visible: true, required: true, is_custom: false, is_locked: false, updated_at: "", ...over,
});
const docType = (type_key: string, label: string, over: Partial<DocumentTypeConfig> = {}): DocumentTypeConfig => ({
  type_key, label, order: 0, visible: true, required: true, allow_multiple: false, is_custom: false,
  is_locked: false, updated_at: "", ...over,
});

const FIELDS = {
  "0": [field("father_name", "Father's Name", 0), field("blood_group", "Blood Group", 0, { required: false }),
        field("permanent_address", "Permanent Address", 0, { visible: false }),
        field("alternate_email", "Alternative Email", 0, { required: false })],
  "1": [field("total_experience_years", "Total Experience (Years)", 1, { field_type: "number" }),
        field("previous_employer", "Previous Employer", 1)],
  "2": [], "3": [],
};
const DOC_TYPES = [
  docType("pan_card", "PAN Card"), docType("aadhaar_card", "Aadhaar Card"),
  docType("experience_letter", "Experience Letter"), docType("other", "Other", { required: false }),
];

type Profile = Record<string, unknown>;
let profile: Profile;
let profileFails: boolean;
let docs: { id: string; document_type: string; file_name: string }[];
let face: { status: string } | null;

function state(over: Profile = {}): Profile {
  return {
    father_name: "Ravi", total_experience_years: "", previous_employer: "", pan_number: "",
    custom_field_values: {}, onboarding_status: "draft", locked: false, completed_steps: [],
    fresher_exempt_fields: ["leaving_reason", "previous_designation", "previous_employer"],
    fresher_exempt_documents: ["experience_letter"], face_required: false, face_status: null,
    face_complete: true, returned_remarks: "", ...over,
  };
}

beforeEach(() => {
  auth.status = "draft"; auth.saved = [];
  profile = state(); profileFails = false; docs = []; face = null;
  for (const f of Object.values(api)) f.mockReset();
  api.get.mockImplementation((url: string) => {
    if (url === "/onboarding/") {
      return profileFails ? Promise.reject({ message: "Network error." }) : Promise.resolve({ data: { data: profile } });
    }
    const body: Record<string, unknown> = {
      "/onboarding/documents/": docs, "/onboarding/field-config/": FIELDS,
      "/onboarding/custom-file-fields/": [], "/onboarding/document-type-config/": DOC_TYPES,
      "/attendance/face-registration/me/": face,
    };
    return Promise.resolve({ data: { data: body[url] ?? null } });
  });
  api.patch.mockResolvedValue({ data: { success: true } });
  api.put.mockResolvedValue({ data: { data: { experiences: [] } } });
  api.refresh.mockResolvedValue(undefined);
});

let el: HTMLDivElement, root: Root;
async function mount() {
  el = document.createElement("div");
  document.body.appendChild(el);
  root = createRoot(el);
  await act(async () => { root.render(<OnboardingPage />); });
  await act(async () => {});
}
afterEach(() => {
  if (!el) return;
  act(() => root.unmount());
  el.remove();
  el = undefined as unknown as HTMLDivElement;
});

const text = () => el.textContent ?? "";
const buttons = () => Array.from(el.querySelectorAll("button")) as HTMLButtonElement[];
const button = (label: string) => {
  const b = buttons().find(x => x.textContent?.trim().includes(label));
  if (!b) throw new Error(`No button "${label}" in: ${buttons().map(x => x.textContent?.trim()).join(" | ")}`);
  return b;
};
async function click(label: string) { await act(async () => { button(label).click(); }); await act(async () => {}); }
const labelOf = (name: string) => Array.from(el.querySelectorAll("label")).find(l => l.textContent?.startsWith(name));
const isMarkedRequired = (name: string) => labelOf(name)?.textContent?.includes("*") ?? false;
const progress = () => el.querySelector('[data-testid="onboarding-progress"]')?.textContent;
// Previous employer is entered through the multi-record experience editor.
const experienceHeader = () => el.querySelector('[data-testid="experience-editor"] .field-label')?.textContent ?? "";
const stepTitle = () => el.querySelector('[aria-current="step"]')?.textContent ?? "";

describe("rules shared with the backend", () => {
  it("treats 0 years (in any spelling) as a fresher, and blank as not answered", () => {
    expect(isFresherValue("0")).toBe(true);
    expect(isFresherValue("0.0")).toBe(true);
    expect(isFresherValue(0)).toBe(true);
    expect(isFresherValue("")).toBe(false);
    expect(isFresherValue(null)).toBe(false);
    expect(isFresherValue("2.5")).toBe(false);
  });
  it("accepts a pending or approved Face ID, never a rejected or missing one", () => {
    expect(faceRegistrationUsable("pending")).toBe(true);
    expect(faceRegistrationUsable("approved")).toBe(true);
    expect(faceRegistrationUsable("rejected")).toBe(false);
    expect(faceRegistrationUsable(null)).toBe(false);
  });
});

describe("fields follow Onboarding Settings", () => {
  it("marks required fields, leaves optional ones unmarked and hides disabled ones", async () => {
    await mount();
    expect(isMarkedRequired("Father's Name")).toBe(true);
    expect(isMarkedRequired("Blood Group")).toBe(false);
    expect(labelOf("Permanent Address")).toBeUndefined();
  });

  it("highlights an empty required field beside it and does not move on", async () => {
    profile = state({ father_name: "" });
    await mount();
    await click("Save & Continue");
    expect(text()).toContain("Please fill in: Father's Name");
    expect(text()).toContain("Father's Name is required.");
    expect(el.querySelector('[aria-invalid="true"]')).not.toBeNull();
    expect(api.patch).not.toHaveBeenCalled();
  });

  it("saves a draft of an incomplete step without the required check", async () => {
    profile = state({ father_name: "" });
    await mount();
    await click("Save Draft");
    expect(api.patch).toHaveBeenCalledWith("/onboarding/step/0/", expect.objectContaining({ father_name: "" }));
    expect(text()).toContain("Draft saved.");
  });
});

describe("alternative email (optional)", () => {
  const altInput = () => {
    const label = labelOf("Alternative Email");
    const id = label?.getAttribute("for");
    return (id ? el.querySelector(`#${CSS.escape(id)}`) : label?.parentElement?.querySelector("input")) as HTMLInputElement | null;
  };
  async function typeAlt(value: string) {
    const input = altInput();
    if (!input) throw new Error("no Alternative Email input");
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
    await act(async () => { setter.call(input, value); input.dispatchEvent(new Event("input", { bubbles: true })); });
  }

  it("is shown in the Personal step and not required", async () => {
    await mount();
    expect(labelOf("Alternative Email")).toBeDefined();
    expect(isMarkedRequired("Alternative Email")).toBe(false);
    await click("Save & Continue");
    expect(api.patch).toHaveBeenCalledWith("/onboarding/step/0/", expect.objectContaining({ alternate_email: "" }));
  });

  it("an invalid address is refused before saving", async () => {
    await mount();
    await typeAlt("not-an-email");
    await click("Save & Continue");
    expect(text()).toContain("Please enter a valid alternative email address.");
    expect(api.patch).not.toHaveBeenCalled();
  });

  it("the candidate's own sign-in email is refused, whatever the case", async () => {
    await mount();
    await typeAlt("CANDIDATE@test.com");
    await click("Save & Continue");
    expect(text()).toContain("Alternative email must be different from your primary email.");
    expect(api.patch).not.toHaveBeenCalled();
  });

  it("shows the server's message when the address belongs to another employee", async () => {
    api.patch.mockRejectedValue({ message: "This email address is already associated with another employee.",
                                  data: { alternate_email: ["This email address is already associated with another employee."] } });
    await mount();
    await typeAlt("someone.else@test.com");
    await click("Save & Continue");
    expect(text()).toContain("This email address is already associated with another employee.");
    expect(api.patch).toHaveBeenCalledWith("/onboarding/step/0/", expect.objectContaining({ alternate_email: "someone.else@test.com" }));
  });
});

describe("freshers and experienced candidates", () => {
  it("drops the previous-employer requirement for a fresher (0 years)", async () => {
    profile = state({ total_experience_years: "0", completed_steps: [0] });
    await mount();                                           // opens on the first incomplete step (Education)
    expect(experienceHeader()).toContain("Previous Experience");
    expect(experienceHeader()).not.toContain("*");
    expect(el.querySelector('[data-testid="fresher-hint"]')).not.toBeNull();
    await click("Save & Continue");
    expect(api.put).toHaveBeenCalledWith("/onboarding/experiences/", { experiences: [] });
    expect(api.patch).toHaveBeenCalledWith("/onboarding/step/1/", expect.anything());
  });

  it("keeps it required for experienced candidates", async () => {
    profile = state({ total_experience_years: "3", completed_steps: [0] });
    await mount();
    expect(experienceHeader()).toContain("*");
    await click("Save & Continue");
    expect(text()).toContain("Previous Employer is required.");
    expect(api.put).not.toHaveBeenCalled();
    expect(api.patch).not.toHaveBeenCalled();
  });
});

describe("nominee details (Emergency & Nominee step)", () => {
  const blankNominee = {
    full_name: "", relationship: "", date_of_birth: null, gender: "", phone: "", address: "",
    nomination_type: "", nomination_type_other: "", percentage: null,
    guardian_name: "", guardian_relationship: "", guardian_phone: "",
  };
  function setup(required: boolean, nominees: unknown[] = []) {
    profile = state({ total_experience_years: "2", completed_steps: [0, 1, 2] });   // opens on step 4 (index 3)
    const base = api.get.getMockImplementation()!;
    api.get.mockImplementation((url: string) => {
      if (url === "/onboarding/field-config/") {
        return Promise.resolve({ data: { data: { ...FIELDS, "3": [field("nominee_details", "Nominee Details", 3, { required })] } } });
      }
      if (url === "/onboarding/nominees/") return Promise.resolve({ data: { data: { nominees } } });
      return base(url);
    });
    // Like the API: a nominee save answers with the saved list.
    api.put.mockImplementation((url: string, body: { nominees?: unknown[] }) => Promise.resolve({
      data: { data: url === "/onboarding/nominees/" ? { nominees: body.nominees } : { experiences: [] } },
    }));
  }
  const editor = () => el.querySelector('[data-testid="nominee-editor"]');
  const nomineeHeader = () => editor()?.querySelector(".field-label")?.textContent ?? "";

  it("is optional by default, shown in the renamed step, and not rendered as a text field", async () => {
    setup(false);
    await mount();
    expect(text()).toContain("Emergency & Nominee");
    expect(editor()).not.toBeNull();
    expect(nomineeHeader()).not.toContain("*");
    expect(labelOf("Nominee Details")).toBeUndefined();        // the settings row has no input of its own
    await click("Save & Continue");
    expect(api.put).toHaveBeenCalledWith("/onboarding/nominees/", { nominees: [], draft: false });
    expect(api.patch).toHaveBeenCalledWith("/onboarding/step/3/", expect.not.objectContaining({ nominee_details: expect.anything() }));
  });

  it("a draft keeps a nominee without a name; Save & Continue asks for the name", async () => {
    setup(false, [{ ...blankNominee, relationship: "father" }]);
    await mount();
    await click("Save Draft");
    expect(api.put).toHaveBeenCalledWith("/onboarding/nominees/", {
      nominees: [expect.objectContaining({ full_name: "", relationship: "father" })], draft: true,
    });
    api.put.mockClear(); api.patch.mockClear();
    await click("Save & Continue");
    expect(text()).toContain("Nominee 1: Full name is required.");
    expect(api.put).not.toHaveBeenCalled();
    expect(api.patch).not.toHaveBeenCalled();
  });

  it("when required in settings, at least one nominee is needed", async () => {
    setup(true);
    await mount();
    expect(nomineeHeader()).toContain("*");
    await click("Save & Continue");
    expect(text()).toContain("Please fill in: Nominee Details");
    expect(api.put).not.toHaveBeenCalled();
  });

  it("shows optional guardian fields only for a minor nominee", async () => {
    const minorDob = `${new Date().getFullYear() - 5}-01-01`;
    setup(false, [{ ...blankNominee, full_name: "Adult", date_of_birth: "1980-01-01" },
                  { ...blankNominee, full_name: "Child", date_of_birth: minorDob }]);
    await mount();
    expect(el.querySelectorAll('[data-testid="nominee-guardian"]').length).toBe(1);
    await click("Save & Continue");
    expect(api.put).toHaveBeenCalledWith("/onboarding/nominees/", expect.objectContaining({ draft: false }));
  });
});

describe("documents", () => {
  beforeEach(() => { profile = state({ total_experience_years: "2", completed_steps: [0, 1, 2, 3] }); });

  it("marks required documents and labels optional ones", async () => {
    await mount();
    expect(stepTitle()).toContain("Documents");
    const row = (key: string) => el.querySelector(`[data-testid="doc-${key}"]`)?.textContent ?? "";
    expect(row("aadhaar_card")).toContain("Aadhaar Card*");
    expect(row("pan_card")).toContain("PAN Card*");
    expect(row("other")).toContain("(optional)");
  });

  it("checks required documents before continuing instead of waiting for submission", async () => {
    profile = state({ total_experience_years: "2", completed_steps: [0, 1, 2, 3], face_required: true, face_complete: false });
    await mount();
    await click("Save & Continue");
    expect(text()).toContain("Please complete the required documents: PAN Card, Aadhaar Card, Experience Letter, PAN Number");
    expect(text()).toContain("Aadhaar Card is required.");
    expect(stepTitle()).toContain("Documents");
  });

  it("does not require the experience letter from a fresher", async () => {
    profile = state({ total_experience_years: "0", completed_steps: [0, 1, 2, 3], pan_number: "ABCDE1234F" });
    docs = [{ id: "1", document_type: "pan_card", file_name: "p.pdf" }, { id: "2", document_type: "aadhaar_card", file_name: "a.pdf" }];
    await mount();
    expect(el.querySelector('[data-testid="doc-experience_letter"]')?.textContent).toContain("(optional)");
  });
});

describe("Face ID", () => {
  it("never fails open: if requirements can't load, submission stays disabled with a Retry", async () => {
    profileFails = true;
    await mount();
    expect(text()).toContain("Couldn't load your onboarding requirements");
    expect(text()).toContain("Submission is disabled until they load.");
    expect(progress()).toContain("0% complete");             // nothing is assumed done or optional
    expect(buttons().some(b => b.textContent?.includes("Documents") && !b.disabled)).toBe(false);

    profileFails = false;
    profile = state({ completed_steps: [0, 1, 2, 3, 4], face_required: true, face_complete: false });
    await click("Retry");
    expect(text()).not.toContain("Couldn't load your onboarding requirements");
    expect(text()).toContain("Face ID");                        // the requirement appears once known
  });

  it("is shown as required when mandatory, and a rejected registration blocks submission", async () => {
    profile = state({ completed_steps: [0, 1, 2, 3, 4], face_required: true, face_status: "rejected", face_complete: false });
    face = { status: "rejected" };
    await mount();
    expect(stepTitle()).toContain("Face ID*");
    expect(text()).toContain("Required");
    expect(text()).toContain("Face ID rejected — please register again");
    expect(button("Submit for Approval").disabled).toBe(true);
  });

  it("allows submission with a registration awaiting HR approval", async () => {
    profile = state({ completed_steps: [0, 1, 2, 3, 4], face_required: true, face_status: "pending", face_complete: true });
    face = { status: "pending" };
    await mount();
    expect(button("Submit for Approval").disabled).toBe(false);
    expect(progress()).toContain("100% complete");
  });

  it("has no Face ID step when it isn't required", async () => {
    profile = state({ completed_steps: [0, 1, 2, 3, 4] });
    await mount();
    expect(text()).not.toContain("Face ID");
    expect(button("Submit for Approval").disabled).toBe(false);
  });
});

describe("progress and submission", () => {
  it("shows progress from saved data on reload", async () => {
    profile = state({ completed_steps: [0, 1, 2] });
    await mount();
    expect(progress()).toContain("60% complete");
    expect(stepTitle()).toContain("Emergency");
  });

  it("takes the candidate to the step the backend says is incomplete", async () => {
    profile = state({ total_experience_years: "2", completed_steps: [0, 1, 2, 3, 4], pan_number: "ABCDE1234F" });
    docs = ["pan_card", "aadhaar_card", "experience_letter"].map((t, i) => ({ id: String(i), document_type: t, file_name: "f.pdf" }));
    api.post.mockRejectedValue({ message: "Please complete the following required fields before submitting: Previous Employer (Education).",
                                 data: { step: 1, missing: ["Previous Employer (Education)"] } });
    await mount();
    await click("Submit for Approval");
    expect(stepTitle()).toContain("Education");
    expect(text()).toContain("Previous Employer is required.");
  });

  it("shows HR's note when the application was returned for correction", async () => {
    auth.status = "submitted";                // stale login copy
    profile = state({ onboarding_status: "rejected", returned_remarks: "Upload a clearer Aadhaar copy." });
    await mount();
    // Status screen first (also after a refresh or a new login) ...
    expect(el.querySelector('[data-testid="sent-back-screen"]')?.textContent).toContain("Sent Back for Corrections");
    expect(el.querySelector('[data-testid="sent-back-remarks"]')?.textContent).toBe("Upload a clearer Aadhaar copy.");
    expect(text()).not.toContain("Profile Submitted!");
    expect(auth.saved).toContain("rejected");
    // ... then Make Corrections opens the wizard, remarks still visible.
    await click("Make Corrections");
    expect(el.querySelector('[data-testid="returned-banner"]')?.textContent).toContain("Upload a clearer Aadhaar copy.");
    expect(el.querySelector('[data-testid="sent-back-screen"]')).toBeNull();
  });

  it("shows the under-review screen while HR is reviewing", async () => {
    profile = state({ onboarding_status: "submitted", locked: true });
    await mount();
    expect(text()).toContain("Profile Submitted!");
  });
});


// ── Approval status: only a status the backend returned moves the candidate ──
describe("awaiting approval and Check Approval Status", () => {
  let assigned: string[];
  const realLocation = window.location;
  beforeEach(() => {
    assigned = [];
    Object.defineProperty(window, "location", {
      configurable: true, writable: true,
      value: { ...realLocation, assign: (u: string) => { assigned.push(u); }, replace: () => {} },
    });
  });
  afterEach(() => {
    Object.defineProperty(window, "location", { configurable: true, writable: true, value: realLocation });
  });
  const onboardingGets = () => api.get.mock.calls.filter(c => c[0] === "/onboarding/").length;

  it("shows the awaiting screen without a Submit button once submitted", async () => {
    profile = state({ onboarding_status: "submitted", locked: true });
    await mount();
    expect(text()).toContain("Profile Submitted!");
    expect(text()).not.toContain("Submit for Approval");
    expect(assigned).toEqual([]);
  });

  it("stays put with a pending message while HR has not approved", async () => {
    profile = state({ onboarding_status: "submitted", locked: true });
    await mount();
    await click("Check Approval Status");
    expect(el.querySelector('[data-testid="approval-status-msg"]')?.textContent)
      .toBe("Your onboarding application is awaiting HR approval.");
    expect(assigned).toEqual([]);
    expect(api.refresh).not.toHaveBeenCalled();
  });

  it("never treats assessments assigned at the candidate stage as approval", async () => {
    profile = state({ onboarding_status: "submitted", locked: true });
    await mount();
    await click("Check Approval Status");
    expect(api.get.mock.calls.some(c => c[0] === "/assessments/my/")).toBe(false);
    expect(assigned).toEqual([]);
  });

  it("on a failed status request stays on the screen with an error and never redirects", async () => {
    profile = state({ onboarding_status: "submitted", locked: true });
    await mount();
    profileFails = true;
    await click("Check Approval Status");
    expect(el.querySelector('[data-testid="approval-status-err"]')?.textContent).toContain("Network error.");
    expect(text()).toContain("Profile Submitted!");
    expect(assigned).toEqual([]);
  });

  it("after HR approval renews the session, then opens the dashboard", async () => {
    profile = state({ onboarding_status: "submitted", locked: true });
    await mount();
    profile = state({ onboarding_status: "complete", locked: true });
    await click("Check Approval Status");
    expect(api.refresh).toHaveBeenCalledTimes(1);
    expect(assigned).toEqual(["/dashboard"]);
    expect(auth.saved).toContain("complete");
  });

  it("does not open the dashboard if the session can't be renewed", async () => {
    profile = state({ onboarding_status: "complete", locked: true });
    api.refresh.mockRejectedValue({ message: "Network error." });
    await mount();
    expect(assigned).toEqual([]);
    expect(el.querySelector('[data-testid="onboarding-approved"]')?.textContent).toContain("Network error.");
  });

  it("an approved candidate is never shown the wizard or Submit again", async () => {
    profile = state({ onboarding_status: "complete", locked: true, completed_steps: [0, 1, 2, 3, 4] });
    await mount();
    expect(text()).not.toContain("Submit for Approval");
    expect(assigned).toEqual(["/dashboard"]);
  });

  it("sent back for corrections: shows the wizard with HR's remarks", async () => {
    profile = state({ onboarding_status: "submitted", locked: true });
    await mount();
    profile = state({ onboarding_status: "rejected", returned_remarks: "Please re-upload your PAN card." });
    await click("Check Approval Status");
    expect(text()).not.toContain("Profile Submitted!");
    expect(text()).toContain("Please re-upload your PAN card.");
    expect(assigned).toEqual([]);
  });

  const readyToSubmit = () => {
    profile = state({ total_experience_years: "2", previous_employer: "Acme", completed_steps: [0, 1, 2, 3, 4], pan_number: "ABCDE1234F" });
    docs = ["pan_card", "aadhaar_card", "experience_letter"].map((t, i) => ({ id: String(i), document_type: t, file_name: "f.pdf" }));
  };

  it("an already-submitted reply shows the awaiting screen, not an error", async () => {
    readyToSubmit();
    api.post.mockRejectedValue({ message: "Onboarding already submitted and awaiting approval.",
                                 data: { onboarding_status: "submitted" } });
    await mount();
    await click("Submit for Approval");
    expect(text()).toContain("Profile Submitted!");
    expect(text()).not.toContain("Submit for Approval");
  });

  it("a double-click sends one submission", async () => {
    readyToSubmit();
    let release: () => void = () => {};
    api.post.mockImplementation(() => new Promise(res => { release = () => res({ data: { data: { onboarding_status: "submitted" } } }); }));
    await mount();
    const submit = button("Submit for Approval");
    await act(async () => { submit.click(); submit.click(); });
    await act(async () => { release(); });
    expect(api.post.mock.calls.filter(c => c[0] === "/onboarding/").length).toBe(1);
    expect(text()).toContain("Profile Submitted!");
  });

  it("submit, HR sends back, Check Approval: the Sent Back screen appears in the same session", async () => {
    readyToSubmit();
    api.post.mockResolvedValue({ data: { data: { onboarding_status: "submitted" } } });
    await mount();
    await click("Submit for Approval");
    expect(text()).toContain("Profile Submitted!");
    profile = { ...profile, onboarding_status: "rejected", locked: false,
                returned_remarks: "Please upload a clear PAN card document." };
    await click("Check Approval Status");
    expect(el.querySelector('[data-testid="sent-back-screen"]')).not.toBeNull();
    expect(el.querySelector('[data-testid="sent-back-remarks"]')?.textContent).toBe("Please upload a clear PAN card document.");
    expect(text()).not.toContain("Profile Submitted!");
    expect(assigned).toEqual([]);
  });

  it("Make Corrections keeps saved details and documents, and resubmitting returns to the awaiting screen", async () => {
    readyToSubmit();
    profile = { ...profile, onboarding_status: "rejected", returned_remarks: "Update your previous employment." };
    await mount();
    await click("Make Corrections");
    expect(el.querySelector('[data-testid="returned-banner"]')?.textContent).toContain("Update your previous employment.");
    expect(progress()).toContain("100% complete");          // saved steps and documents still count
    expect(api.delete).not.toHaveBeenCalled();
    api.post.mockResolvedValue({ data: { data: { onboarding_status: "submitted" } } });
    await click("Submit for Approval");
    expect(text()).toContain("Profile Submitted!");
    expect(el.querySelector('[data-testid="sent-back-screen"]')).toBeNull();
    expect(assigned).toEqual([]);
  });

  it("a second send-back shows the new remarks on the status screen again", async () => {
    readyToSubmit();
    profile = { ...profile, onboarding_status: "rejected", returned_remarks: "First note." };
    await mount();
    await click("Make Corrections");
    api.post.mockResolvedValue({ data: { data: { onboarding_status: "submitted" } } });
    await click("Submit for Approval");
    profile = { ...profile, onboarding_status: "rejected", returned_remarks: "Second note." };
    await click("Check Approval Status");
    expect(el.querySelector('[data-testid="sent-back-remarks"]')?.textContent).toBe("Second note.");
  });

  it("Check Approval on the Sent Back screen: a failure shows an error and stays", async () => {
    profile = state({ onboarding_status: "rejected", returned_remarks: "Fix PAN." });
    await mount();
    profileFails = true;
    await click("Check Approval Status");
    expect(el.querySelector('[data-testid="approval-status-err"]')?.textContent).toContain("Network error.");
    expect(el.querySelector('[data-testid="sent-back-screen"]')).not.toBeNull();
    expect(assigned).toEqual([]);
  });

  it("Check Approval on the Sent Back screen after HR approves opens the dashboard", async () => {
    profile = state({ onboarding_status: "rejected", returned_remarks: "Fix PAN." });
    await mount();
    profile = state({ onboarding_status: "complete", locked: true });
    await click("Check Approval Status");
    expect(api.refresh).toHaveBeenCalledTimes(1);
    expect(assigned).toEqual(["/dashboard"]);
  });

  it("ignores repeated clicks while a check is in progress", async () => {
    profile = state({ onboarding_status: "submitted", locked: true });
    await mount();
    const before = onboardingGets();
    let release: () => void = () => {};
    api.get.mockImplementationOnce(() => new Promise(res => { release = () => res({ data: { data: profile } }); }));
    await act(async () => { button("Check Approval Status").click(); });
    await act(async () => { buttons().find(b => b.textContent?.includes("Checking"))?.click(); });
    await act(async () => { release(); });
    expect(onboardingGets() - before).toBe(1);
  });
});
