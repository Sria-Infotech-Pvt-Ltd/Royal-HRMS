"use client";

import { useState, useEffect, useCallback, useMemo, useRef } from "react";
import { useRouter } from "next/navigation";
import dynamic from "next/dynamic";
import clientApi, { markIntentionalLogout, refreshSession } from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { getStoredUser, setOnboardingStatus, clearAuth } from "@/lib/auth";
import { alternateEmailError } from "@/lib/alternateEmail";
import DocPreviewModal from "@/components/DocPreviewModal";
import type { FaceRegistrationRequest } from "@/types/faceRegistration";
import type { OnboardingFieldConfigByStep, CustomFieldFileValue } from "@/types/onboardingFieldConfig";
import type { DocumentTypeConfig } from "@/types/documentTypeConfig";
import type { ProfileForm, OnboardingState } from "./_types";
import { isFresherValue, faceRegistrationUsable } from "./_types";
import DynamicStepFields from "./_components/DynamicStepFields";
import { ExperienceRecordsEditor } from "@/components/ExperienceRecordsEditor";
import {
  EXPERIENCE_FIELD_KEYS, experiencePayload, experienceProblem, type ExperienceRecord,
} from "@/lib/experienceRecords";
import { NomineeRecordsEditor } from "@/components/NomineeRecordsEditor";
import {
  NOMINEE_SETTING_KEY, nomineePayload, nomineeProblem, type NomineeRecord,
} from "@/lib/nomineeRecords";

// Loaded on demand (next/dynamic, client-only) only when the modal is opened,
// so face-api.js and the capture engine are not part of this route's first-load JS.
const FaceRegistrationModal = dynamic(() => import("@/components/FaceRegistrationModal"), { ssr: false });

// Previous employer / designation / reason for leaving are entered as a list
// of experience records (PUT /onboarding/experiences/); the backend copies
// the first record into those three profile fields, so required-field and
// fresher rules work on them unchanged.
const isExperienceKey = (key: string) => (EXPERIENCE_FIELD_KEYS as readonly string[]).includes(key);

// ── Types ─────────────────────────────────────────────────────────────────────

interface UploadedDoc { id: string; document_type: string; document_type_display: string; file?: string; file_name: string; uploaded_at: string; }

const EMPTY: ProfileForm = {
  date_of_birth: "", gender: "", marital_status: "", father_name: "", blood_group: "",
  current_address: "", permanent_address: "",
  highest_qualification: "", institution: "", year_of_passing: "", specialization: "",
  total_experience_years: "", previous_employer: "", previous_designation: "", leaving_reason: "",
  account_number: "", ifsc_code: "", bank_name: "", bank_branch_name: "",
  account_holder_name: "", account_type: "",
  emergency_name: "", emergency_relationship: "", emergency_phone: "", emergency_email: "",
  pan_number: "",
  alternate_email: "",
};

const PAN_RE = /^[A-Za-z]{5}[0-9]{4}[A-Za-z]$/;
const PAN_CARD = "pan_card";
const FACE_STEP_INDEX = 5;

const STEPS = [
  { label: "Personal",               shortLabel: "Personal",   icon: "ti-user"          },
  { label: "Education & Experience", shortLabel: "Education",  icon: "ti-school"        },
  { label: "Bank Details",           shortLabel: "Bank",       icon: "ti-building-bank" },
  { label: "Emergency & Nominee",    shortLabel: "Emergency",  icon: "ti-urgent"        },
  { label: "Documents",              shortLabel: "Documents",  icon: "ti-files"         },
];

// Appended only when the admin's org-wide Face ID Verification toggle
// (Attendance Settings) is mandatory — see the faceMandatory fetch below. When
// off, the step doesn't exist at all: the employee never sees it, and
// "Submit for Approval" appears directly after Documents. When on, it's
// required — the submit button below stays disabled until a face
// registration has actually been submitted (see canSubmit). Always the LAST
// step so steps 0-4's indices (and all the tab === N checks throughout this
// file) never shift.
const FACE_STEP = { label: "Face ID", shortLabel: "Face ID", icon: "ti-face-id" };

const INP = "field-input";

// ── Component ───────────────────────────────────────────────────────────────

export default function OnboardingPage() {
  const router = useRouter();
  const [loggingOut, setLoggingOut] = useState(false);
  const [tab,       setTab]       = useState(0);
  const [form,      setForm]      = useState<ProfileForm>(EMPTY);
  const [docs,      setDocs]      = useState<UploadedDoc[]>([]);
  const [saving,    setSaving]    = useState(false);
  const [saveMsg,   setSaveMsg]   = useState<string | null>(null);
  const [saveErr,   setSaveErr]   = useState<string | null>(null);
  const [uploading,    setUploading]    = useState<string | null>(null);
  const [panErr,       setPanErr]       = useState<string | null>(null);
  const [panSaving,    setPanSaving]    = useState(false);
  // "Submitted — awaiting HR" comes only from the backend status (load, Check
  // Approval Status, or a successful submit), never from a separate local flag.
  const [isAlreadySubmitted, setIsAlreadySubmitted] = useState(false);
  // Sent back for corrections: false shows the status screen with HR's
  // remarks; "Make Corrections" sets it and opens the wizard.
  const [correcting,         setCorrecting]         = useState(false);
  const [checkingApproval,   setCheckingApproval]   = useState(false);
  // Result of the last "Check Approval Status" click (or why it failed).
  const [approvalMsg,        setApprovalMsg]        = useState<string | null>(null);
  const [approvalErr,        setApprovalErr]        = useState<string | null>(null);
  // HR has approved (status "complete"): the portal is handing over to the app.
  const [approved,           setApproved]           = useState(false);
  const [approvedErr,        setApprovedErr]        = useState<string | null>(null);
  const checkingRef  = useRef(false);
  const submittingRef = useRef(false);
  const leavingRef   = useRef(false);
  const [highestSaved, setHighestSaved] = useState(-1);
  const fileRefs = useRef<Record<string, HTMLInputElement | null>>({});

  // Per-company configurable fields (steps 0-3) — see Settings > Onboarding
  // Fields. Empty object until fetched; DynamicStepFields renders nothing for
  // a step until its config arrives, same "nothing to show yet" behavior as
  // every other useFetch-backed list in this app.
  const [fieldConfig, setFieldConfig] = useState<OnboardingFieldConfigByStep>({});
  const [experiences, setExperiences] = useState<ExperienceRecord[]>([]);
  const [nominees, setNominees] = useState<NomineeRecord[]>([]);
  const [customValues, setCustomValues] = useState<Record<string, string>>({});
  const [customFileValues, setCustomFileValues] = useState<CustomFieldFileValue[]>([]);
  // Per-company configurable document types (Settings > Onboarding Fields >
  // Documents) — same fetch-all-filter-visible pattern as fieldConfig above.
  const [docTypeConfig, setDocTypeConfig] = useState<DocumentTypeConfig[]>([]);
  const docTypes = docTypeConfig.filter(t => t.visible).sort((a, b) => a.order - b.order);
  const [uploadingFileKey, setUploadingFileKey] = useState<string | null>(null);
  const [fileUploadError, setFileUploadError] = useState<string | null>(null);

  const [faceRegistration, setFaceRegistration] = useState<Partial<FaceRegistrationRequest> | null>(null);
  const [showFaceCapture, setShowFaceCapture] = useState(false);

  // Requirements and progress as the backend computes them (GET /onboarding/).
  // Until they load, submission stays disabled — the portal never guesses
  // that Face ID or anything else is optional.
  const [obState, setObState] = useState<OnboardingState | null>(null);
  const [stateError, setStateError] = useState<string | null>(null);
  const [invalidKeys, setInvalidKeys] = useState<ReadonlySet<string>>(new Set());
  const [invalidDocs, setInvalidDocs] = useState<ReadonlySet<string>>(new Set());
  const positioned = useRef(false);

  // Face ID is mandatory only when Attendance Settings says so AND the company
  // has Face Attendance — decided by the backend, which enforces the same rule.
  const faceMandatory = Boolean(obState?.face_required);
  const steps = useMemo(() => (faceMandatory ? [...STEPS, FACE_STEP] : STEPS), [faceMandatory]);
  const faceDone = !faceMandatory || faceRegistrationUsable(faceRegistration?.status ?? obState?.face_status);
  const canSubmit = obState !== null && faceDone;

  const isFresher = isFresherValue(form.total_experience_years);
  const exemptFields = useMemo(
    () => new Set(isFresher ? (obState?.fresher_exempt_fields ?? []) : []),
    [isFresher, obState],
  );
  const exemptDocs = useMemo(
    () => new Set(isFresher ? (obState?.fresher_exempt_documents ?? []) : []),
    [isFresher, obState],
  );
  // The step's visible fields, with freshers' previous-job fields made optional.
  const stepConfigsFor = useCallback((step: number) => (fieldConfig[String(step)] ?? [])
    .filter(c => c.visible)
    .map(c => (exemptFields.has(c.field_key) ? { ...c, required: false } : c)), [fieldConfig, exemptFields]);
  const docRequired = useCallback((dt: DocumentTypeConfig) => dt.required && !exemptDocs.has(dt.type_key), [exemptDocs]);

  // Completed steps come from saved data, so progress survives a reload.
  const doneSteps = useMemo(() => {
    const done = new Set(obState?.completed_steps ?? []);
    if (faceMandatory && faceDone) done.add(FACE_STEP_INDEX);
    return done;
  }, [obState, faceMandatory, faceDone]);
  const firstIncomplete = steps.findIndex((_, i) => !doneSteps.has(i));
  const reachable = Math.max(highestSaved + 1, firstIncomplete === -1 ? steps.length - 1 : firstIncomplete);

  useEffect(() => {
    const user = getStoredUser();
    if (user?.onboarding_status === "submitted") setIsAlreadySubmitted(true);
  }, []);

  const refetchFaceRegistration = useCallback(() => {
    clientApi.get(API.attendance.faceRegistration.me).then(r => {
      setFaceRegistration(r.data?.data ?? null);
    }).catch(() => {});
  }, []);

  // HR approval is confirmed by the backend (status "complete"). The route
  // guard reads the status from the signed access token, which still says
  // "submitted" until it is renewed — so renew it first, then do a full
  // navigation (the guard sends the employee on to any assigned assessments).
  // Only ever called with a status the backend returned, never on a failure.
  const openApprovedHome = useCallback(async () => {
    if (leavingRef.current) return;
    leavingRef.current = true;
    setApproved(true);
    setApprovedErr(null);
    setOnboardingStatus("complete");
    try {
      await refreshSession();
    } catch (err: unknown) {
      leavingRef.current = false;
      setApprovedErr((err as { message?: string })?.message
        ?? "Your onboarding is approved, but we couldn't open your dashboard. Please try again.");
      return;
    }
    window.location.assign("/dashboard");
  }, []);

  const applyState = useCallback((d: Partial<OnboardingState>) => {
    setObState({
      onboarding_status: d.onboarding_status ?? "",
      locked: Boolean(d.locked),
      completed_steps: d.completed_steps ?? [],
      fresher_exempt_fields: d.fresher_exempt_fields ?? [],
      fresher_exempt_documents: d.fresher_exempt_documents ?? [],
      face_required: Boolean(d.face_required),
      face_status: d.face_status ?? null,
      face_complete: Boolean(d.face_complete),
      returned_remarks: d.returned_remarks ?? "",
    });
    setStateError(null);
    // The stored login copy can be stale: HR may have sent the application
    // back (or the candidate submitted elsewhere) since it was saved.
    if (d.onboarding_status) {
      setIsAlreadySubmitted(d.onboarding_status === "submitted");
      if (d.onboarding_status !== "rejected") setCorrecting(false);
      if (d.onboarding_status === "complete") openApprovedHome();
      else setOnboardingStatus(d.onboarding_status);
    }
  }, [openApprovedHome]);

  // Profile + requirements. `fillForm` only on the first load so a refresh
  // after saving never overwrites what the candidate is typing.
  const fillFormFrom = useCallback((d: Record<string, unknown>) => {
    setForm(prev => ({ ...prev, ...Object.fromEntries(
      Object.keys(EMPTY).map(k => [k, (d[k] as string | undefined) ?? ""])
    ) }));
    setCustomValues(
      Object.fromEntries(
        Object.entries((d.custom_field_values ?? {}) as Record<string, unknown>)
          .map(([k, v]) => [k, v == null ? "" : String(v)]),
      ),
    );
  }, []);

  const loadProfile = useCallback((fillForm: boolean) => {
    return clientApi.get(API.onboarding.profile).then(r => {
      const d = r.data?.data ?? {};
      if (fillForm) fillFormFrom(d);
      applyState(d);
    }).catch((err: unknown) => {
      setStateError((err as { message?: string })?.message ?? "Couldn't load your onboarding details.");
    });
  }, [applyState, fillFormFrom]);

  const refreshProgress = useCallback(() => { loadProfile(false); }, [loadProfile]);

  useEffect(() => {
    refetchFaceRegistration();
  }, [refetchFaceRegistration]);

  // Open on the first step that still needs something (or the final step,
  // ready to submit, when nothing does) — once, after loading.
  useEffect(() => {
    if (positioned.current || !obState) return;
    positioned.current = true;
    const target = firstIncomplete === -1 ? steps.length - 1 : firstIncomplete;
    if (target > 0) {
      setHighestSaved(target - 1);
      setTab(target);
    }
  }, [obState, firstIncomplete, steps.length]);

  // Moving on after approval is driven only by the onboarding status the
  // backend returns (applyState -> openApprovedHome). Assessments assigned at
  // the candidate stage are not an approval and never move the candidate on.


  useEffect(() => {
    loadProfile(true);
    clientApi.get(API.onboarding.experiences).then(r => {
      setExperiences(r.data?.data?.experiences ?? []);
    }).catch(() => {});
    clientApi.get(API.onboarding.nominees).then(r => {
      setNominees(r.data?.data?.nominees ?? []);
    }).catch(() => {});
    clientApi.get(API.onboarding.documents).then(r => {
      setDocs(r.data?.data ?? []);
    }).catch(() => {});
    clientApi.get(API.onboarding.fieldConfig).then(r => {
      setFieldConfig(r.data?.data ?? {});
    }).catch(() => {});
    clientApi.get(API.onboarding.customFileFields).then(r => {
      setCustomFileValues(r.data?.data ?? []);
    }).catch(() => {});
    clientApi.get(API.onboarding.documentTypeConfig).then(r => {
      setDocTypeConfig(r.data?.data ?? []);
    }).catch(() => {});
  }, [loadProfile]);

  async function handleCustomFileUpload(fieldKey: string, file: File) {
    setFileUploadError(null);
    setUploadingFileKey(fieldKey);
    try {
      const formData = new FormData();
      formData.append("field_key", fieldKey);
      formData.append("file", file);
      await clientApi.post(API.onboarding.customFileFields, formData, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      const { data } = await clientApi.get(API.onboarding.customFileFields);
      setCustomFileValues(data?.data ?? []);
    } catch (err: unknown) {
      setFileUploadError((err as { message?: string })?.message ?? "Failed to upload file. Please try again.");
    } finally {
      setUploadingFileKey(null);
    }
  }

  async function handleCustomFileDelete(fieldKey: string, valueId: number) {
    setFileUploadError(null);
    try {
      await clientApi.delete(API.onboarding.customFileFieldDetail(valueId));
      setCustomFileValues(prev => prev.filter(v => v.id !== valueId));
    } catch (err: unknown) {
      setFileUploadError((err as { message?: string })?.message ?? "Failed to delete file. Please try again.");
    }
  }

  async function handleLogout() {
    setLoggingOut(true);
    try {
      markIntentionalLogout();
      await clientApi.post(API.auth.logout, {});
    } catch { /* proceed regardless */ } finally {
      clearAuth();
      router.replace("/login");
    }
  }

  function set(field: keyof ProfileForm, value: string) {
    setForm(prev => ({ ...prev, [field]: value }));
  }

  function setCustom(fieldKey: string, value: string) {
    setCustomValues(prev => ({ ...prev, [fieldKey]: value }));
  }

  // Required fields of a step that are still empty — keys and labels.
  // The first experience record stands in for the three single fields.
  function experienceFieldValue(key: string): string {
    const first = experiencePayload(experiences)[0];
    if (!first) return "";
    if (key === "previous_employer") return first.employer;
    if (key === "previous_designation") return first.designation;
    return first.leaving_reason;
  }
  const experienceShown = stepConfigsFor(1).some(c => isExperienceKey(c.field_key));
  const experienceRequired = stepConfigsFor(1).some(c => c.field_key === "previous_employer" && c.required);
  // Nominee Details is one Onboarding Settings row (step 3) for the whole list
  // (PUT /onboarding/nominees/); it has no profile column of its own.
  const nomineeShown = stepConfigsFor(3).some(c => c.field_key === NOMINEE_SETTING_KEY);
  const nomineeRequired = stepConfigsFor(3).some(c => c.field_key === NOMINEE_SETTING_KEY && c.required);

  function missingFields(step: number) {
    return stepConfigsFor(step)
      .filter(c => c.required)
      .filter(c => {
        // File-type fields have no entry in `customValues` at all — their
        // presence is checked against the uploaded-files list instead (same
        // choke-point fix as the backend's _field_value()), or a required
        // file field would report missing forever, even after upload.
        if (c.field_type === "file") {
          return !customFileValues.some(v => v.field_key === c.field_key);
        }
        const value = c.is_custom ? customValues[c.field_key]
          : isExperienceKey(c.field_key) ? experienceFieldValue(c.field_key)
          : c.field_key === NOMINEE_SETTING_KEY ? (nomineePayload(nominees).length ? "added" : "")
          : form[c.field_key as keyof ProfileForm];
        // Number-typed profile fields (e.g. year_of_passing) come back from
        // GET /onboarding/ as a raw JSON number, not a string — String(...)
        // makes this check work for a typed string and a loaded number alike
        // (and keeps a fresher's 0 years counted as filled).
        return !String(value ?? "").trim();
      });
  }

  // Required documents not yet uploaded (plus the PAN number, which is
  // mandatory whenever the PAN card is required or uploaded).
  function missingDocuments() {
    const missing = docTypes.filter(dt => docRequired(dt) && !uploadedTypes.has(dt.type_key));
    const panCard = docTypes.find(dt => dt.type_key === PAN_CARD);
    const panNeeded = Boolean(panCard) && (docRequired(panCard!) || uploadedTypes.has(PAN_CARD));
    const panMissing = panNeeded && !form.pan_number.trim();
    return { missing, panMissing };
  }

  // Checks a step and marks what is missing; returns an error message or null.
  function validateStep(step: number): string | null {
    if (step <= 3) {
      const missing = missingFields(step);
      // Alternative email (optional): format/length and not the sign-in
      // email — the same rules the backend applies.
      const altShown = stepConfigsFor(step).some(c => c.field_key === "alternate_email");
      const altProblem = altShown ? alternateEmailError(form.alternate_email, getStoredUser()?.email) : null;
      const bad = new Set(missing.map(c => c.field_key));
      if (altProblem) bad.add("alternate_email");
      const xpProblem = step === 1 && experienceShown ? experienceProblem(experiences) : null;
      if (xpProblem) bad.add("previous_employer");
      const nomProblem = step === 3 && nomineeShown ? nomineeProblem(nominees) : null;
      if (nomProblem) bad.add(NOMINEE_SETTING_KEY);
      setInvalidKeys(bad);
      if (missing.length) return `Please fill in: ${missing.map(c => c.label).join(", ")}`;
      return altProblem ?? xpProblem ?? nomProblem;
    }
    if (step === 4) {
      const { missing, panMissing } = missingDocuments();
      const keys = new Set(missing.map(dt => dt.type_key));
      if (panMissing) keys.add(PAN_CARD);
      setInvalidDocs(keys);
      const labels = [...missing.map(dt => dt.label), ...(panMissing ? ["PAN Number"] : [])];
      return labels.length ? `Please complete the required documents: ${labels.join(", ")}` : null;
    }
    if (step === FACE_STEP_INDEX && !faceDone) {
      return faceRegistration?.status === "rejected"
        ? "Your Face ID registration was rejected. Please register your Face ID again."
        : "Please complete Face ID registration.";
    }
    return null;
  }

  // Saves the current step's fields. `draft` skips the required-field check
  // so a half-finished step can be kept (the backend accepts partial saves;
  // requirements are enforced on Continue and at submission).
  async function saveSection(draft = false): Promise<boolean> {
    setSaveMsg(null); setSaveErr(null);

    if (!draft) {
      const problem = validateStep(tab);
      if (problem) {
        setSaveErr(problem);
        return false;
      }
    }

    // Documents are saved as they are uploaded; confirm them with the backend
    // (the same check it applies at submission) before moving on.
    if (tab === 4) {
      if (draft) return true;
      try {
        await clientApi.patch(API.onboarding.profileStep(4), {});
        return true;
      } catch (err: unknown) {
        setSaveErr((err as { message?: string })?.message ?? "Please upload all required documents.");
        return false;
      }
    }
    // Face ID is submitted via the FaceRegistrationModal.
    if (tab > 4) return true;

    // Custom field values for this step ride along in the same PATCH body —
    // the backend filters incoming keys to this step's configured fields
    // (built-in and custom alike), same as it already does for `form`.
    const stepConfigs = fieldConfig[String(tab)] ?? [];
    const customForStep = Object.fromEntries(
      stepConfigs.filter(c => c.is_custom && c.field_type !== "file").map(c => [c.field_key, customValues[c.field_key] ?? ""]),
    );

    // The experience list is saved first (it sets the three single fields);
    // those fields are left out of the step PATCH so it can't overwrite them.
    const stepForm = Object.fromEntries(Object.entries(form).filter(([k]) => !isExperienceKey(k)));

    setSaving(true);
    try {
      if (tab === 1 && experienceShown) {
        const xpProblem = experienceProblem(experiences);
        if (xpProblem) { setSaveErr(xpProblem); setInvalidKeys(new Set(["previous_employer"])); return false; }
        const saved = await clientApi.put<{ data: { experiences: ExperienceRecord[] } }>(
          API.onboarding.experiences, { experiences: experiencePayload(experiences) },
        );
        setExperiences(saved.data?.data?.experiences ?? []);
      }
      // Nominees are saved before the step (its required check counts them).
      // Drafts may keep a nominee without a name; Save & Next may not.
      if (tab === 3 && nomineeShown) {
        const saved = await clientApi.put<{ data: { nominees: NomineeRecord[] } }>(
          API.onboarding.nominees, { nominees: nomineePayload(nominees), draft },
        );
        setNominees(saved.data?.data?.nominees ?? []);
      }
      const res = await clientApi.patch<{ success: boolean; message: string }>(
        API.onboarding.profileStep(tab), { ...stepForm, ...customForStep },
      );
      if (res.data?.success === false) {
        setSaveErr(res.data.message ?? "Please fill in all required fields.");
        return false;
      }
      setSaveMsg(draft ? "Draft saved." : "Saved successfully.");
      setTimeout(() => setSaveMsg(null), 2500);
      refreshProgress();
      return true;
    } catch (err: unknown) {
      const e = err as { message?: string; data?: Record<string, unknown> };
      // Field-specific refusals (e.g. alternative email already in use) —
      // highlight that field as well as showing the message.
      const badKeys = Object.keys(e?.data ?? {}).filter(k => k in EMPTY);
      if (badKeys.length) setInvalidKeys(new Set(badKeys));
      setSaveErr(e?.message ?? "Save failed. Please try again.");
      return false;
    } finally {
      setSaving(false);
    }
  }

  function goTo(step: number) {
    setInvalidKeys(new Set());
    setInvalidDocs(new Set());
    setSaveErr(null);
    setTab(step);
  }

  async function next() {
    const ok = await saveSection();
    if (ok && tab < steps.length - 1) {
      setHighestSaved(prev => Math.max(prev, tab));
      goTo(tab + 1);
    }
  }

  // PAN's number is captured at the moment its proof document is uploaded,
  // not on a separate form step — matches how real onboarding flows tie the
  // two together. Validates format + global uniqueness server-side before
  // the file itself is ever sent, so a duplicate/invalid PAN blocks the
  // upload with an immediate, specific error instead of silently accepting
  // an unusable document.
  async function handlePanCardUpload(file: File) {
    const value = form.pan_number.trim().toUpperCase();
    if (!value) {
      setPanErr("Enter your PAN number before uploading the PAN card.");
      return;
    }
    if (!PAN_RE.test(value)) {
      setPanErr("Enter a valid PAN (e.g. ABCDE1234F) — 5 letters, 4 digits, 1 letter.");
      return;
    }
    setPanErr(null);
    setPanSaving(true);
    try {
      await clientApi.patch(API.onboarding.profileStep(4), { pan_number: value });
    } catch (err: unknown) {
      setPanErr((err as { message?: string })?.message ?? "Could not save PAN number. Please try again.");
      return;
    } finally {
      setPanSaving(false);
    }
    set("pan_number", value);
    await handleUpload("pan_card", file);
  }

  async function handleUpload(docType: string, file: File) {
    setUploading(docType);
    try {
      // If a document of this type already exists, delete it first
      const existing = docs.find(d => d.document_type === docType);
      if (existing) {
        await clientApi.delete(API.onboarding.documentDetail(existing.id));
      }
      const fd = new FormData();
      fd.append("document_type", docType);
      fd.append("file", file);
      await clientApi.post(API.onboarding.documents, fd);
      const r = await clientApi.get(API.onboarding.documents);
      setDocs(r.data?.data ?? []);
      setInvalidDocs(prev => { const n = new Set(prev); n.delete(docType); return n; });
      refreshProgress();
    } catch (err: unknown) {
      setSaveErr((err as { message?: string })?.message ?? "Upload failed. Max 5 MB, PDF/JPG/PNG only.");
    } finally {
      setUploading(null);
    }
  }

  async function handleSubmit() {
    // One submission at a time: a double-click must not send it twice.
    if (submittingRef.current) return;
    submittingRef.current = true;
    try {
      await submitOnce();
    } finally {
      submittingRef.current = false;
    }
  }

  async function submitOnce() {
    const ok = await saveSection();
    if (!ok) {
      // The save may have been refused because HR already acted on the
      // application — reload the real status so the right screen shows.
      refreshProgress();
      return;
    }
    setSaving(true);
    try {
      await clientApi.post(API.onboarding.submit, {}, { timeout: 60000 });
      setHighestSaved(steps.length - 1);
      setOnboardingStatus("submitted");
      setObState(prev => (prev ? { ...prev, onboarding_status: "submitted", locked: true } : prev));
      setApprovalMsg(null);
      setApprovalErr(null);
      setCorrecting(false);
      setIsAlreadySubmitted(true);
    } catch (err: unknown) {
      const e = err as { message?: string; data?: { step?: number; onboarding_status?: string } };
      // Already submitted (another tab, or an earlier click that did go
      // through): that is the awaiting-approval screen, not an error.
      if (e?.data?.onboarding_status === "submitted") {
        setOnboardingStatus("submitted");
        setIsAlreadySubmitted(true);
        return;
      }
      if (e?.data?.onboarding_status === "complete") {
        openApprovedHome();
        return;
      }
      const message = e?.message ?? "Submission failed. Please try again.";
      // The backend names the step that still needs attention — go there and
      // mark what is missing, instead of leaving the candidate to hunt for it.
      const step = e?.data?.step;
      if (typeof step === "number" && step >= 0 && step < steps.length && step !== tab) {
        goTo(step);
        validateStep(step);
      }
      setSaveErr(message);
      refreshProgress();
    } finally {
      setSaving(false);
    }
  }

  const uploadedTypes = new Set(docs.map(d => d.document_type));

  // Reads the current onboarding status from the backend. Only a status the
  // backend actually returned can move the candidate on; a failed request
  // keeps them here with a message and never assumes approval.
  async function handleCheckApproval() {
    if (checkingRef.current) return;
    checkingRef.current = true;
    setCheckingApproval(true);
    setApprovalMsg(null);
    setApprovalErr(null);
    try {
      const r = await clientApi.get(API.onboarding.profile);
      const d = r.data?.data ?? {};
      const current = typeof d.onboarding_status === "string" ? d.onboarding_status : "";
      if (!current) throw new Error("Couldn't read your approval status. Please try again.");
      if (current === "submitted") {
        setApprovalMsg("Your onboarding application is awaiting HR approval.");
        applyState(d);
      } else if (current === "complete") {
        applyState(d);                    // -> openApprovedHome()
      } else {
        // Sent back for corrections (or reopened): the latest saved details
        // and HR's remarks, from this same response. "rejected" shows the
        // Sent Back for Corrections screen; anything else, the wizard.
        fillFormFrom(d);
        applyState(d);
        if (current === "rejected") setCorrecting(false);
      }
    } catch (err: unknown) {
      setApprovalErr((err as { message?: string })?.message
        ?? "Couldn't check your approval status. Please try again.");
    } finally {
      checkingRef.current = false;
      setCheckingApproval(false);
    }
  }

  // ── Approved: handing over to the app ──────────────────────────────────────
  if (approved) {
    return (
      <div style={ROOT_STYLE}>
        <div style={{ ...CARD_STYLE, textAlign: "center", padding: "3rem 2rem", maxWidth: 480 }} data-testid="onboarding-approved">
          <h2 style={{ fontSize: "1.4rem", fontWeight: 700, color: "var(--on-bg)", marginBottom: ".75rem" }}>Onboarding Approved</h2>
          {approvedErr ? (
            <>
              <p role="alert" style={{ color: "var(--error)", lineHeight: 1.6, marginBottom: "1.5rem" }}>{approvedErr}</p>
              <button type="button" className="btn btn-filled" onClick={() => { openApprovedHome(); }}>Try again</button>
            </>
          ) : (
            <p style={{ color: "var(--on-variant)", lineHeight: 1.6 }}>
              <i className="ti ti-loader-2 animate-spin" style={{ fontSize: 15 }} /> Opening your dashboard…
            </p>
          )}
        </div>
      </div>
    );
  }

  // ── Sent back for corrections ──────────────────────────────────────────────
  if (obState?.onboarding_status === "rejected" && !correcting) {
    return (
      <div style={ROOT_STYLE}>
        <div style={{ ...CARD_STYLE, padding: "2.5rem 2rem", maxWidth: 520 }} data-testid="sent-back-screen">
          <div style={{ fontSize: ".75rem", fontWeight: 600, letterSpacing: ".05em", textTransform: "uppercase", color: "var(--on-variant)", marginBottom: ".35rem" }}>
            Onboarding Application Status
          </div>
          <h2 style={{ fontSize: "1.4rem", fontWeight: 700, color: "var(--warning, var(--on-bg))", marginBottom: ".75rem" }}>
            Sent Back for Corrections
          </h2>
          <p style={{ color: "var(--on-variant)", lineHeight: 1.6, marginBottom: "1.25rem" }}>
            Your onboarding application has been reviewed by HR and requires some corrections before approval.
          </p>
          <div style={{ background: "var(--bg-low)", border: "1px solid var(--outline-v)", borderRadius: 8, padding: ".85rem 1rem", marginBottom: "1.5rem" }}>
            <div style={{ fontWeight: 700, fontSize: ".85rem", marginBottom: ".35rem" }}>HR Remarks</div>
            <div data-testid="sent-back-remarks" style={{ whiteSpace: "pre-wrap", lineHeight: 1.55 }}>
              {obState.returned_remarks || "HR did not add remarks. Please contact HR to find out what needs to be corrected."}
            </div>
          </div>
          <div style={{ display: "flex", gap: ".75rem", flexWrap: "wrap" }}>
            <button type="button" className="btn btn-filled" onClick={() => { setApprovalMsg(null); setApprovalErr(null); setCorrecting(true); }}>
              <i className="ti ti-edit" style={{ fontSize: 15 }} /> Make Corrections
            </button>
            <button type="button" className="btn" onClick={handleCheckApproval} disabled={checkingApproval}>
              {checkingApproval
                ? <><i className="ti ti-loader-2 animate-spin" style={{ fontSize: 15 }} /> Checking…</>
                : <><i className="ti ti-refresh" style={{ fontSize: 15 }} /> Check Approval Status</>}
            </button>
          </div>
          {approvalErr && (
            <p role="alert" data-testid="approval-status-err" style={{ marginTop: "1rem", fontSize: ".85rem", color: "var(--error)" }}>{approvalErr}</p>
          )}
        </div>
        <button
          onClick={handleLogout}
          disabled={loggingOut}
          type="button"
          style={{
            position: "fixed", bottom: 24, right: 24, zIndex: 100,
            display: "flex", alignItems: "center", gap: 7,
            padding: "10px 18px", borderRadius: 10,
            border: "1.5px solid var(--outline-v)",
            background: "#fff",
            boxShadow: "0 2px 12px rgba(0,0,0,0.10)",
            cursor: loggingOut ? "not-allowed" : "pointer",
            fontSize: ".84rem", fontWeight: 500,
            color: "var(--on-variant)",
          }}
        >
          {loggingOut
            ? <><i className="ti ti-loader-2 animate-spin" style={{ fontSize: 15 }} /> Logging out…</>
            : <><i className="ti ti-logout" style={{ fontSize: 15 }} /> Logout</>
          }
        </button>
      </div>
    );
  }

  // ── Submitted screen ───────────────────────────────────────────────────────
  if (isAlreadySubmitted) {
    return (
      <div style={ROOT_STYLE}>
        <div style={{ ...CARD_STYLE, textAlign: "center", padding: "3rem 2rem", maxWidth: 480 }}>
          <div style={{ width: 72, height: 72, borderRadius: "50%", background: "var(--success-c)", display: "flex", alignItems: "center", justifyContent: "center", margin: "0 auto 1.5rem", fontSize: 32 }}>
            <i className="ti ti-check" style={{ color: "var(--success)", fontSize: 36 }} />
          </div>
          <h2 style={{ fontSize: "1.4rem", fontWeight: 700, color: "var(--on-bg)", marginBottom: ".75rem" }}>Profile Submitted!</h2>
          <p style={{ color: "var(--on-variant)", lineHeight: 1.6, marginBottom: "1.5rem" }}>
            Your onboarding details have been sent for HR review.<br />
            You will receive access once approved.
          </p>
          <p style={{ fontSize: ".82rem", color: "var(--outline)", background: "var(--bg-low)", padding: ".75rem 1rem", borderRadius: 8, marginBottom: "1.5rem" }}>
            You can close this tab. We will notify you by email when approved.
          </p>
          <button
            onClick={handleCheckApproval}
            disabled={checkingApproval}
            type="button"
            style={{
              display: "inline-flex", alignItems: "center", gap: 7,
              padding: "10px 20px", borderRadius: 10,
              border: "1.5px solid var(--primary)",
              background: "var(--primary)",
              color: "#fff",
              cursor: checkingApproval ? "not-allowed" : "pointer",
              fontSize: ".9rem", fontWeight: 600,
              opacity: checkingApproval ? 0.7 : 1,
            }}
          >
            {checkingApproval
              ? <><i className="ti ti-loader-2 animate-spin" style={{ fontSize: 15 }} /> Checking…</>
              : <><i className="ti ti-refresh" style={{ fontSize: 15 }} /> Check Approval Status</>
            }
          </button>
          {approvalMsg && (
            <p role="status" data-testid="approval-status-msg" style={{ marginTop: "1rem", fontSize: ".85rem", color: "var(--on-variant)" }}>{approvalMsg}</p>
          )}
          {approvalErr && (
            <p role="alert" data-testid="approval-status-err" style={{ marginTop: "1rem", fontSize: ".85rem", color: "var(--error)" }}>{approvalErr}</p>
          )}
        </div>

        <button
          onClick={handleLogout}
          disabled={loggingOut}
          type="button"
          style={{
            position: "fixed", bottom: 24, right: 24, zIndex: 100,
            display: "flex", alignItems: "center", gap: 7,
            padding: "10px 18px", borderRadius: 10,
            border: "1.5px solid var(--outline-v)",
            background: "#fff",
            boxShadow: "0 2px 12px rgba(0,0,0,0.10)",
            cursor: loggingOut ? "not-allowed" : "pointer",
            fontSize: ".84rem", fontWeight: 500,
            color: "var(--on-variant)",
          }}
        >
          {loggingOut
            ? <><i className="ti ti-loader-2 animate-spin" style={{ fontSize: 15 }} /> Logging out…</>
            : <><i className="ti ti-logout" style={{ fontSize: 15 }} /> Logout</>
          }
        </button>
      </div>
    );
  }

  // ── Wizard ─────────────────────────────────────────────────────────────────
  return (
    <div style={ROOT_STYLE}>
      <div style={{ width: "100%", maxWidth: 820 }}>

        {/* ── Header ── */}
        <div style={{ textAlign: "center", marginBottom: "2.5rem" }}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src="/logo.png"
            alt="Royal HRMS"
            style={{ height: 56, width: "auto", objectFit: "contain", margin: "0 auto 1.25rem", display: "block" }}
          />
          <h1 style={{ fontSize: "1.75rem", fontWeight: 700, color: "var(--on-bg)", marginBottom: ".5rem", letterSpacing: "-.02em" }}>
            Complete Your Profile
          </h1>
          <p style={{ color: "var(--on-variant)", fontSize: ".95rem" }}>
            Fill in your details to get started. Your information is kept secure.
          </p>
        </div>

        {/* ── Step Indicator ── */}
        <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "center", marginBottom: "2.5rem", overflowX: "auto", padding: "0 .5rem" }}>
          {steps.map((step, i) => {
            const isDone   = doneSteps.has(i);
            const isActive = i === tab;
            const canOpen  = i <= reachable;
            return (
              <div key={step.label} style={{ display: "flex", alignItems: "flex-start", flexShrink: 0 }}>
                <button
                  type="button"
                  onClick={() => { if (canOpen) goTo(i); }}
                  disabled={!canOpen}
                  aria-current={isActive ? "step" : undefined}
                  style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 10, background: "none", border: "none", cursor: canOpen ? "pointer" : "default", padding: "0 4px", minWidth: 88, opacity: canOpen ? 1 : 0.45 }}
                >
                  <div style={{
                    width: 58, height: 58, borderRadius: "50%",
                    display: "flex", alignItems: "center", justifyContent: "center",
                    background: isDone ? "var(--success)" : isActive ? "var(--primary)" : "#fff",
                    border: isDone ? "2.5px solid var(--success)" : isActive ? "2.5px solid var(--primary)" : "2px solid var(--outline-v)",
                    boxShadow: isActive ? "0 0 0 5px rgba(30,78,140,0.12), 0 4px 12px rgba(30,78,140,0.18)" : isDone ? "0 2px 8px rgba(27,138,107,0.18)" : "none",
                    transition: "all 0.25s ease",
                  }}>
                    {isDone
                      ? <i className="ti ti-check" style={{ fontSize: 24, color: "#fff" }} />
                      : <i className={`ti ${step.icon}`} style={{ fontSize: 22, color: isActive ? "#fff" : "var(--outline)" }} />
                    }
                  </div>
                  <div style={{ textAlign: "center" }}>
                    <div style={{ fontSize: 10, fontWeight: 700, letterSpacing: ".07em", textTransform: "uppercase", color: isDone ? "var(--success)" : isActive ? "var(--primary)" : "var(--outline)", marginBottom: 3 }}>
                      {isDone ? "Done" : `Step ${i + 1}`}
                    </div>
                    <div style={{ fontSize: 12, fontWeight: isActive ? 700 : 500, color: isActive ? "var(--on-bg)" : isDone ? "var(--success)" : "var(--on-variant)", maxWidth: 80, lineHeight: 1.3 }}>
                      {step.shortLabel}{step === FACE_STEP && <Req />}
                    </div>
                  </div>
                </button>

                {i < steps.length - 1 && (
                  <div style={{ display: "flex", alignItems: "center", paddingTop: 29, margin: "0 -4px" }}>
                    <div style={{ width: 28, height: 2, background: isDone ? "var(--success)" : "var(--outline-v)", borderRadius: 2, transition: "background 0.3s" }} />
                    <i className="ti ti-chevron-right" style={{ fontSize: 14, color: isDone ? "var(--success)" : "var(--outline-v)", margin: "0 -2px", transition: "color 0.3s" }} />
                    <div style={{ width: 28, height: 2, background: isDone ? "var(--success)" : "var(--outline-v)", borderRadius: 2, transition: "background 0.3s" }} />
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {/* ── Form card ── */}
        <div style={CARD_STYLE}>
          <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: "1.5rem", paddingBottom: "1rem", borderBottom: "1px solid var(--outline-v)" }}>
            <div style={{ width: 38, height: 38, borderRadius: 10, background: "rgba(30,78,140,0.08)", display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0 }}>
              <i className={`ti ${steps[tab].icon}`} style={{ fontSize: 18, color: "var(--primary)" }} />
            </div>
            <div>
              <div style={{ fontSize: ".7rem", fontWeight: 600, textTransform: "uppercase", letterSpacing: ".06em", color: "var(--outline)", marginBottom: 2 }}>Step {tab + 1} of {steps.length}</div>
              <div style={{ fontSize: "1.05rem", fontWeight: 700, color: "var(--on-bg)" }}>{steps[tab].label}</div>
            </div>
            <div style={{ marginLeft: "auto", textAlign: "right" }}>
              <div data-testid="onboarding-progress" style={{ fontSize: ".75rem", color: "var(--on-variant)", marginBottom: 4 }}>{Math.round((doneSteps.size / steps.length) * 100)}% complete</div>
              <div style={{ width: 100, height: 5, borderRadius: 3, background: "var(--outline-v)", overflow: "hidden" }}>
                <div style={{ height: "100%", width: `${(doneSteps.size / steps.length) * 100}%`, background: "var(--primary)", borderRadius: 3, transition: "width 0.4s ease" }} />
              </div>
            </div>
          </div>

          {stateError && (
            <div className="alert alert-error" style={{ marginBottom: "1.25rem", display: "flex", justifyContent: "space-between", alignItems: "center", gap: "1rem" }}>
              <span>Couldn&apos;t load your onboarding requirements: {stateError} Submission is disabled until they load.</span>
              <button className="btn btn-ghost" type="button" onClick={refreshProgress}>Retry</button>
            </div>
          )}
          {obState?.onboarding_status === "rejected" && (
            <div className="alert alert-warn" data-testid="returned-banner" style={{ marginBottom: "1.25rem", flexDirection: "column", gap: 4 }}>
              HR has returned your application for corrections. Please update it and submit again.
              {obState.returned_remarks && <div><strong>HR&apos;s note:</strong> {obState.returned_remarks}</div>}
            </div>
          )}
          {saveErr && <div className="alert alert-error"  style={{ marginBottom: "1.25rem" }}>{saveErr}</div>}
          {saveMsg && <div className="alert alert-success" style={{ marginBottom: "1.25rem" }}>{saveMsg}</div>}

          {tab <= 3 && (
            <DynamicStepFields
              configs={tab === 1 ? stepConfigsFor(1).filter(c => !isExperienceKey(c.field_key))
                : stepConfigsFor(tab).filter(c => c.field_key !== NOMINEE_SETTING_KEY)}
              invalidKeys={invalidKeys}
              form={form}
              customValues={customValues}
              onBuiltinChange={set}
              onCustomChange={setCustom}
              customFileValues={customFileValues}
              uploadingFileKey={uploadingFileKey}
              fileUploadError={fileUploadError}
              onCustomFileUpload={handleCustomFileUpload}
              onCustomFileDelete={handleCustomFileDelete}
            />
          )}
          {tab === 1 && experienceShown && (
            <ExperienceRecordsEditor
              records={experiences}
              onChange={next => { setExperiences(next); setInvalidKeys(prev => { const n = new Set(prev); n.delete("previous_employer"); return n; }); }}
              disabled={saving}
              required={experienceRequired}
              invalid={invalidKeys.has("previous_employer")}
            />
          )}
          {tab === 3 && nomineeShown && (
            <NomineeRecordsEditor
              records={nominees}
              onChange={next => { setNominees(next); setInvalidKeys(prev => { const n = new Set(prev); n.delete(NOMINEE_SETTING_KEY); return n; }); }}
              disabled={saving}
              required={nomineeRequired}
              invalid={invalidKeys.has(NOMINEE_SETTING_KEY)}
            />
          )}
          {tab === 1 && stepConfigsFor(1).some(c => c.field_key === "total_experience_years") && (
            <p data-testid="fresher-hint" style={{ fontSize: ".8rem", color: "var(--on-variant)", marginTop: ".75rem" }}>
              <i className="ti ti-info-circle" style={{ fontSize: 13 }} /> Fresher? Enter <strong>0</strong> for Total Experience —
              previous employer details and the experience letter then become optional.
            </p>
          )}
          {tab === 4 && (
            <TabDocuments
              docTypes={docTypes}
              isRequired={docRequired}
              invalid={invalidDocs}
              docs={docs}
              uploadedTypes={uploadedTypes}
              uploading={uploading}
              fileRefs={fileRefs}
              onUpload={handleUpload}
              panNumber={form.pan_number}
              onPanNumberChange={v => { set("pan_number", v); setPanErr(null); }}
              onPanCardUpload={handlePanCardUpload}
              onPanValidationError={setPanErr}
              panErr={panErr}
              panSaving={panSaving}
            />
          )}
          {tab === 5 && faceMandatory && (
            <TabFaceId
              registration={faceRegistration}
              onRegister={() => setShowFaceCapture(true)}
            />
          )}

          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: "2rem", paddingTop: "1.25rem", borderTop: "1px solid var(--outline-v)" }}>
            <button className="btn btn-ghost" onClick={() => goTo(tab - 1)} disabled={tab === 0 || saving} type="button">
              <i className="ti ti-arrow-left" style={{ fontSize: 14 }} /> Previous
            </button>
            {tab < steps.length - 1 ? (
              <div style={{ display: "flex", gap: ".75rem" }}>
                {tab <= 3 && (
                  <button className="btn btn-ghost" onClick={() => saveSection(true)} disabled={saving} type="button">
                    Save Draft
                  </button>
                )}
                <button className="btn btn-filled" onClick={next} disabled={saving} type="button">
                  {saving
                    ? <><i className="ti ti-loader-2 animate-spin" style={{ fontSize: 14 }} /> Saving…</>
                    : <>Save & Continue <i className="ti ti-arrow-right" style={{ fontSize: 14 }} /></>
                  }
                </button>
              </div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: ".5rem" }}>
                <div style={{ display: "flex", gap: ".75rem" }}>
                  <button
                    className="btn btn-filled"
                    onClick={handleSubmit}
                    disabled={saving || !canSubmit}
                    type="button"
                    style={{ background: "var(--success)", borderColor: "var(--success)" }}
                    title={canSubmit ? undefined : obState ? "Complete Face ID registration (Step 6) before submitting." : "Your onboarding requirements haven't loaded yet."}
                  >
                    {saving
                      ? <><i className="ti ti-loader-2 animate-spin" style={{ fontSize: 14 }} /> Submitting…</>
                      : <><i className="ti ti-check" style={{ fontSize: 14 }} /> Submit for Approval</>
                    }
                  </button>
                </div>
                {!canSubmit && obState && (
                  <span style={{ fontSize: ".78rem", color: "var(--outline)" }}>
                    Complete Face ID registration (Step 6) to enable submission.
                  </span>
                )}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* ── Fixed logout button ── */}
      <button
        onClick={handleLogout}
        disabled={loggingOut}
        type="button"
        style={{
          position: "fixed", bottom: 24, right: 24, zIndex: 100,
          display: "flex", alignItems: "center", gap: 7,
          padding: "10px 18px", borderRadius: 10,
          border: "1.5px solid var(--outline-v)",
          background: "#fff",
          boxShadow: "0 2px 12px rgba(0,0,0,0.10)",
          cursor: loggingOut ? "not-allowed" : "pointer",
          fontSize: ".84rem", fontWeight: 500,
          color: "var(--on-variant)",
        }}
      >
        {loggingOut
          ? <><i className="ti ti-loader-2 animate-spin" style={{ fontSize: 15 }} /> Logging out…</>
          : <><i className="ti ti-logout" style={{ fontSize: 15 }} /> Logout</>
        }
      </button>

      {showFaceCapture && (
        <FaceRegistrationModal
          mode="register"
          onClose={() => { setShowFaceCapture(false); refetchFaceRegistration(); refreshProgress(); }}
        />
      )}
    </div>
  );
}

// ── Layout constants ───────────────────────────────────────────────────────────

const ROOT_STYLE: React.CSSProperties = {
  minHeight: "100vh",
  background: "linear-gradient(140deg, #f0f4ff 0%, #e9effe 45%, #f3f0ff 100%)",
  display: "flex",
  flexDirection: "column",
  alignItems: "center",
  justifyContent: "flex-start",
  padding: "3rem 1rem 4rem",
};

const CARD_STYLE: React.CSSProperties = {
  background: "#fff",
  borderRadius: 16,
  padding: "2rem",
  boxShadow: "0 4px 24px rgba(30,78,140,0.08), 0 1px 4px rgba(0,0,0,0.04)",
  border: "1px solid rgba(30,78,140,0.08)",
};

// ── Shared: required marker ───────────────────────────────────────────────────
const Req = () => <span style={{ color: "var(--error, #dc2626)", marginLeft: 2 }}>*</span>;

// ── Tab: Documents ────────────────────────────────────────────────────────────

function TabDocuments({
  docTypes, isRequired, invalid, docs, uploadedTypes, uploading, fileRefs, onUpload,
  panNumber, onPanNumberChange, onPanCardUpload, onPanValidationError, panErr, panSaving,
}: {
  docTypes: DocumentTypeConfig[];
  isRequired: (dt: DocumentTypeConfig) => boolean;
  invalid: ReadonlySet<string>;
  docs: UploadedDoc[];
  uploadedTypes: Set<string>;
  uploading: string | null;
  fileRefs: React.RefObject<Record<string, HTMLInputElement | null>>;
  onUpload: (docType: string, file: File) => void;
  panNumber: string;
  onPanNumberChange: (v: string) => void;
  onPanCardUpload: (file: File) => void;
  onPanValidationError: (msg: string) => void;
  panErr: string | null;
  panSaving: boolean;
}) {
  const [preview, setPreview] = useState<UploadedDoc | null>(null);

  return (
    <>
      {preview && preview.file && (
        <DocPreviewModal
          name={preview.document_type_display}
          fileName={preview.file_name}
          fileUrl={preview.file}
          onClose={() => setPreview(null)}
        />
      )}
      <div>
        <p style={{ color: "var(--on-variant)", marginBottom: "1.25rem", fontSize: ".9rem", lineHeight: 1.6 }}>
          Upload clear scans or photos. Accepted: PDF, JPG, PNG · Max 5 MB each.
          Documents marked <Req /> are required.
        </p>
        <div style={{ display: "flex", flexDirection: "column", gap: ".875rem" }}>
          {docTypes.map(dt => {
            const uploaded     = uploadedTypes.has(dt.type_key);
            const uploaded_doc = docs.find(d => d.document_type === dt.type_key);
            const isPan        = dt.type_key === "pan_card";
            const isUploading  = uploading === dt.type_key || (isPan && panSaving);
            const panBlocked   = isPan && !PAN_RE.test(panNumber.trim());
            const required     = isRequired(dt);
            const flagged      = invalid.has(dt.type_key);
            return (
              <div key={dt.type_key} data-testid={`doc-${dt.type_key}`} style={{
                padding: "1rem 1.25rem", borderRadius: 12,
                border: `1.5px solid ${flagged ? "var(--error, #dc2626)" : uploaded ? "var(--success)" : "var(--outline-v)"}`,
                background: uploaded ? "var(--success-c)" : "#fff",
                transition: "all 0.2s",
              }}>
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "1rem" }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                    <div style={{ width: 36, height: 36, borderRadius: 9, background: uploaded ? "var(--success)" : "var(--bg-high)", display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0 }}>
                      <i className={uploaded ? "ti ti-file-check" : "ti ti-file-upload"} style={{ color: uploaded ? "#fff" : "var(--on-variant)", fontSize: 18 }} />
                    </div>
                    <div>
                      <div style={{ fontWeight: 600, fontSize: ".9rem", color: "var(--on-bg)" }}>
                        {dt.label}{required ? <Req /> : <span style={{ fontWeight: 400, fontSize: ".75rem", color: "var(--outline)", marginLeft: 6 }}>(optional)</span>}
                      </div>
                      {flagged && (
                        <div role="alert" style={{ fontSize: ".75rem", color: "var(--error, #dc2626)", marginTop: 2 }}>
                          {uploaded ? "Enter the PAN number for this document." : `${dt.label} is required.`}
                        </div>
                      )}
                      {uploaded && uploaded_doc && (
                        <div style={{ fontSize: ".78rem", color: "var(--success)", marginTop: 2 }}>
                          <i className="ti ti-check" style={{ fontSize: 11 }} /> {uploaded_doc.file_name}
                        </div>
                      )}
                    </div>
                  </div>
                  <div style={{ display: "flex", gap: ".5rem", alignItems: "center", flexShrink: 0 }}>
                    <input
                      type="file"
                      accept=".pdf,.jpg,.jpeg,.png"
                      style={{ display: "none" }}
                      ref={el => { fileRefs.current[dt.type_key] = el; }}
                      onChange={e => {
                        const file = e.target.files?.[0];
                        if (file) {
                          if (isPan) onPanCardUpload(file);
                          else onUpload(dt.type_key, file);
                        }
                        e.target.value = "";
                      }}
                    />
                    {uploaded && uploaded_doc?.file && (
                      <button
                        className="btn btn-ghost"
                        style={{ fontSize: ".83rem" }}
                        onClick={() => setPreview(uploaded_doc)}
                        type="button"
                      >
                        <i className="ti ti-eye" style={{ fontSize: 13 }} /> View
                      </button>
                    )}
                    <button
                      className="btn btn-ghost"
                      style={{ fontSize: ".83rem", borderColor: uploaded ? "var(--success)" : undefined, color: uploaded ? "var(--success)" : undefined }}
                      onClick={() => {
                        // Validate before ever opening the file picker, not just
                        // via a disabled attribute — a disabled button swallows
                        // the click entirely, leaving the user with no visible
                        // reason why "Upload" does nothing (see handlePanCardUpload,
                        // which already has these exact messages but never used to
                        // run because the click that would trigger it was blocked
                        // one step earlier).
                        if (panBlocked) {
                          onPanValidationError(
                            panNumber.trim()
                              ? "Enter a valid PAN (e.g. ABCDE1234F) — 5 letters, 4 digits, 1 letter."
                              : "Enter your PAN number before uploading the PAN card.",
                          );
                          return;
                        }
                        fileRefs.current[dt.type_key]?.click();
                      }}
                      disabled={isUploading}
                      type="button"
                    >
                      {isUploading
                        ? <><i className="ti ti-loader-2 animate-spin" style={{ fontSize: 13 }} /> Uploading…</>
                        : uploaded ? "Replace" : "Upload"
                      }
                    </button>
                  </div>
                </div>
                {isPan && (
                  <div style={{ marginTop: ".75rem", paddingTop: ".75rem", borderTop: "1px solid var(--outline-v)" }}>
                    <label className="field-label">PAN Number<Req /></label>
                    <input
                      className={INP}
                      style={{ maxWidth: 220 }}
                      maxLength={10}
                      value={panNumber}
                      onChange={e => onPanNumberChange(e.target.value.toUpperCase())}
                      placeholder="e.g. ABCDE1234F"
                    />
                    {panErr ? (
                      <div style={{ fontSize: ".78rem", color: "var(--error, #dc2626)", marginTop: 4 }}>{panErr}</div>
                    ) : (
                      <div style={{ fontSize: ".72rem", color: "var(--on-variant)", marginTop: 4 }}>
                        Checked against every other employee before the upload goes through — enter it first.
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </>
  );
}

// ── Tab: Face ID ──────────────────────────────────────────────────────────────
// Only rendered when the admin's org-wide Face ID Verification toggle
// (Attendance Settings) is mandatory — see faceMandatory above; when off, the
// step doesn't exist and "Submit for Approval" is reachable directly after
// Documents (see canSubmit/steps above). Capture goes through the same
// FaceRegistrationModal/useFaceRegistrationCapture flow used on the Profile
// page; "registered" here just means submitted — HR approval happens
// afterwards, but submission is already unblocked at that point (canSubmit
// above only checks that a registration exists, not its approval status).

function TabFaceId({
  registration, onRegister,
}: {
  registration: Partial<FaceRegistrationRequest> | null;
  onRegister: () => void;
}) {
  const status = registration?.status;

  return (
    <div>
      <div style={{ fontWeight: 600, fontSize: ".9rem", marginBottom: ".5rem" }}>
        Face ID registration<Req /> <span style={{ fontSize: ".75rem", color: "var(--error, #dc2626)", fontWeight: 600 }}>Required</span>
      </div>
      <p style={{ color: "var(--on-variant)", marginBottom: "1.25rem", fontSize: ".9rem", lineHeight: 1.6 }}>
        Your organisation requires a registered face ID for web clock-in/out. Register once here —
        we run a quick liveness check to confirm it&apos;s really you, then send it to HR for approval.
        You can submit your onboarding once it&apos;s registered (HR approval can follow later); if it&apos;s
        rejected, you&apos;ll need to register again before submitting.
      </p>
      <div style={{
        display: "flex", alignItems: "center", justifyContent: "space-between", gap: "1rem",
        padding: "1rem 1.25rem", borderRadius: 12,
        border: `1.5px solid ${status === "rejected" ? "var(--error, #dc2626)" : status ? "var(--success)" : "var(--outline-v)"}`,
        background: status && status !== "rejected" ? "var(--success-c)" : "#fff",
      }}>
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <div style={{ width: 36, height: 36, borderRadius: 9, background: status === "rejected" ? "var(--error, #dc2626)" : status ? "var(--success)" : "var(--bg-high)", display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0 }}>
            <i className="ti ti-face-id" style={{ color: status ? "#fff" : "var(--on-variant)", fontSize: 18 }} />
          </div>
          <div>
            <div style={{ fontWeight: 600, fontSize: ".9rem", color: "var(--on-bg)" }}>
              {status === "approved" && "Face ID approved"}
              {status === "pending" && "Face ID submitted — pending HR approval"}
              {status === "rejected" && "Face ID rejected — please register again"}
              {!status && "Face ID not yet registered"}
            </div>
          </div>
        </div>
        {status === "pending" ? (
          // No re-submit affordance while a request is already awaiting HR
          // review — matches the self-service Profile page's rule for the
          // same state. Without this, repeatedly clicking through here
          // (most likely exactly what happens during onboarding, while
          // waiting on HR) creates duplicate pending requests; the backend
          // now also rejects a second one outright, but hiding the button
          // is the actual fix for the confusing "why did clicking do
          // nothing" experience that would otherwise cause.
          <span style={{ fontSize: ".83rem", color: "var(--on-variant)", fontWeight: 600 }}>
            Awaiting review
          </span>
        ) : (
          <button
            className="btn btn-ghost"
            style={{ fontSize: ".83rem", borderColor: status ? "var(--success)" : undefined, color: status ? "var(--success)" : undefined }}
            onClick={onRegister}
            type="button"
          >
            {status === "approved" ? "Update" : status ? "Register Again" : "Register Face ID"}
          </button>
        )}
      </div>
    </div>
  );
}
