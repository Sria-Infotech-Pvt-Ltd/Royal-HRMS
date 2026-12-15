export interface ProfileForm {
  date_of_birth: string; gender: string; marital_status: string;
  father_name: string; blood_group: string;
  current_address: string; permanent_address: string;
  highest_qualification: string; institution: string;
  year_of_passing: string; specialization: string;
  total_experience_years: string; previous_employer: string;
  previous_designation: string; leaving_reason: string;
  account_number: string; ifsc_code: string; bank_name: string;
  bank_branch_name: string; account_holder_name: string; account_type: string;
  emergency_name: string; emergency_relationship: string;
  emergency_phone: string; emergency_email: string;
  pan_number: string;
  alternate_email: string;
}

// Extra keys GET /onboarding/ returns alongside the profile — what the backend
// itself enforces, so the portal shows and checks exactly the same rules.
export interface OnboardingState {
  onboarding_status: string;
  locked: boolean;
  completed_steps: number[];
  fresher_exempt_fields: string[];
  fresher_exempt_documents: string[];
  face_required: boolean;
  face_status: "pending" | "approved" | "rejected" | null;
  face_complete: boolean;
  returned_remarks: string;
}

// Freshers record 0 years of experience; the previous-job fields and the
// experience letter are then never required (same rule as the backend).
export function isFresherValue(value: unknown): boolean {
  const text = String(value ?? "").trim();
  return text !== "" && Number(text) === 0;
}

// A pending (awaiting HR) or approved Face ID lets onboarding be submitted;
// a rejected one has to be registered again.
export function faceRegistrationUsable(status: string | null | undefined): boolean {
  return status === "pending" || status === "approved";
}
