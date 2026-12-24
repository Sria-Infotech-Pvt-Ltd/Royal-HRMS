// ─── Face registration ─────────────────────────────────────────────────────
// Types for the employee face-enrollment approval workflow. Mirrors
// apps.attendance.models.FaceRegistrationRequest and
// apps.attendance.serializers_face_registration on the backend.
//
// The raw face_embedding vector is never part of these types on purpose —
// FaceRegistrationReadSerializer excludes it from every response, and the
// frontend never needs it once a request has been submitted.

export type FaceRegistrationStatus = "pending" | "approved" | "rejected";

export interface FaceRegistrationRequest {
  id:                      string;
  employee_name:           string;
  profile_photo_url?: string | null;
  employee_email:          string;
  /** Employee ID and branch, so an approver can tell people apart without opening anything. */
  employee_code:           string;
  branch_name:             string;
  liveness_passed:         boolean;
  liveness_score:          number | null;
  embedding_model_version: string;
  // Set only when captured through the multi-frame + quality-gate pipeline
  // (see hooks/useFaceLivenessCapture.ts's CaptureQualityMeta) — null for
  // any registration captured before it existed, or through a path that
  // hasn't adopted it. capture_variance: lower = the individual frames
  // agreed with each other more closely before being averaged.
  capture_frame_count:     number | null;
  capture_variance:        number | null;
  /** 0-1 capture quality (null for registrations captured before it was measured). */
  capture_quality_score?:  number | null;
  status:                  FaceRegistrationStatus;
  approved_by_name:        string;
  approved_at:             string | null;
  notes:                   string;
  created_at:              string;
}

/** Body for POST /api/attendance/face-registration/ — never a raw image.
 *  capture_frame_count/capture_variance are optional — see CaptureQualityMeta
 *  in hooks/useFaceLivenessCapture.ts; omitted entirely for a single-frame
 *  capture. */
export interface FaceRegistrationSubmitPayload {
  face_embedding:       number[];
  liveness_passed:      boolean;
  liveness_score:       number | null;
  /** Must be true — the backend rejects the request otherwise. Confirms the
   *  employee ticked the consent notice shown before capture started. */
  consent_acknowledged: boolean;
  /** The version of the consent notice actually displayed (lib/faceApi/consentNotice.ts): "v2" or "v3". */
  consent_text_version: string;
  capture_frame_count?: number;
  capture_variance?:    number;
  /** Optional new recognition model descriptor (plan Phase 3) - becomes the new-model reference on approval. */
  shadow_embedding?:     number[];
  shadow_model_version?: string;
  /** 0-1 capture quality of the frames the reference was built from (lib/faceApi/captureQuality.ts). */
  capture_quality_score?: number | null;
}

/** Body for PATCH /api/attendance/face-registration/<id>/review/ */
export interface FaceRegistrationDecisionPayload {
  status: Extract<FaceRegistrationStatus, "approved" | "rejected">;
  notes?: string;
}

export interface PaginatedFaceRegistrations {
  results:     FaceRegistrationRequest[];
  count:       number;
  page:        number;
  page_size:   number;
  total_pages: number;
}

// ─── HR-initiated registration (register/update on someone's behalf) ──────
// Mirrors FaceRegistrationEmployeeSerializer — deliberately a minimal
// projection, not the full employee profile (no bank/address/PII fields).
export interface FaceRegistrationEmployee {
  uuid:        string;
  employee_id: string;
  full_name:   string;
  email:       string;
  branch:      string;
  department:  string;
  designation: string;
  profile_photo_url?: string | null;
  /** Their Face ID state: approved (usable), pending, rejected, or none (nothing registered). */
  face_status: FaceRegistrationStatus | "none";
}

/** How many active employees are in each Face ID state, and how many have not completed registration. */
export interface FaceRosterCounts {
  total:      number;
  approved:   number;
  pending:    number;
  rejected:   number;
  none:       number;
  incomplete: number;
}

/** What the employee list can be narrowed to; "" shows everyone, "incomplete" shows everyone without a usable Face ID. */
export type FaceRosterFilter = "" | "incomplete" | FaceRegistrationStatus | "none";

export interface PaginatedFaceRegistrationEmployees {
  counts?:     Partial<FaceRosterCounts>;
  results:     FaceRegistrationEmployee[];
  count:       number;
  page:        number;
  page_size:   number;
  total_pages: number;
}

/** Body for POST /api/attendance/face-registration/register/ — same optional
 *  capture-quality fields as FaceRegistrationSubmitPayload above. */
export interface FaceRegistrationHRRegisterPayload {
  employee_uuid:        string;
  face_embedding:       number[];
  liveness_passed:      boolean;
  liveness_score:       number | null;
  /** Must be true — the backend rejects the request otherwise. Confirms HR
   *  obtained the employee's consent in person before this witnessed capture. */
  consent_acknowledged: boolean;
  /** The version of the consent notice actually displayed (lib/faceApi/consentNotice.ts): "v2" or "v3". */
  consent_text_version: string;
  capture_frame_count?: number;
  capture_variance?:    number;
  /** Optional new recognition model descriptor (plan Phase 3) - becomes the new-model reference on approval. */
  shadow_embedding?:     number[];
  shadow_model_version?: string;
  /** 0-1 capture quality of the frames the reference was built from (lib/faceApi/captureQuality.ts). */
  capture_quality_score?: number | null;
}

/** An extra face reference learned for an employee (metadata only - the embedding never leaves the server). */
export type FaceTemplateSource = "auto_punch" | "shadow_enrolment";

export interface FaceTemplate {
  id:                  string;
  source:              FaceTemplateSource;
  model_version:       string;
  /** Legacy-model distance to the approved registration when the reference was learned (lower = surer). */
  anchor_distance:     number | null;
  is_active:           boolean;
  created_at:          string;
  last_matched_at:     string | null;
  deactivated_at:      string | null;
  deactivated_by_name: string;
  deactivation_reason: string;
}

export interface PaginatedFaceTemplates {
  results:     FaceTemplate[];
  count:       number;
  page:        number;
  page_size:   number;
  total_pages: number;
}

/** A punch pattern HR should look at (backend services_face_anomalies). Only the flags that fired are present. */
export type FaceAnomalyFlag = "repeated_refusals" | "lockouts" | "borderline" | "new_device" | "location_jump";

export interface FaceAnomaly {
  employee_uuid: string;
  employee_id:   string;
  employee_name: string;
  branch:        string;
  flags:         Partial<Record<FaceAnomalyFlag, number>>;
}

export interface PaginatedFaceAnomalies {
  results:     FaceAnomaly[];
  count:       number;
  page:        number;
  page_size:   number;
  total_pages: number;
}
