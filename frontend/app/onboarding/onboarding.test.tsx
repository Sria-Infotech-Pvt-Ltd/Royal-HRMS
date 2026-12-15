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

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() }));
vi.mock("@/lib/clientApi", () => ({ default: api, markIntentionalLogout: () => {} }));
const auth = vi.hoisted(() => ({ status: "draft" as string, saved: [] as string[] }));
vi.mock("@/lib/auth", () => ({
  getStoredUser: () => ({ onboarding_status: auth.status }),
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
        field("permanent_address", "Permanent Address", 0, { visible: false })],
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

describe("freshers and experienced candidates", () => {
  it("drops the previous-employer requirement for a fresher (0 years)", async () => {
    profile = state({ total_experience_years: "0", completed_steps: [0] });
    await mount();                                           // opens on the first incomplete step (Education)
    expect(isMarkedRequired("Previous Employer")).toBe(false);
    expect(el.querySelector('[data-testid="fresher-hint"]')).not.toBeNull();
    await click("Save & Continue");
    expect(api.patch).toHaveBeenCalledWith("/onboarding/step/1/", expect.anything());
  });

  it("keeps it required for experienced candidates", async () => {
    profile = state({ total_experience_years: "3", completed_steps: [0] });
    await mount();
    expect(isMarkedRequired("Previous Employer")).toBe(true);
    await click("Save & Continue");
    expect(text()).toContain("Previous Employer is required.");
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
    expect(el.querySelector('[data-testid="returned-banner"]')?.textContent).toContain("Upload a clearer Aadhaar copy.");
    expect(text()).not.toContain("Profile Submitted!");
    expect(auth.saved).toContain("rejected");
  });

  it("shows the under-review screen while HR is reviewing", async () => {
    profile = state({ onboarding_status: "submitted", locked: true });
    await mount();
    expect(text()).toContain("Profile Submitted!");
  });
});
