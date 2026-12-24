// Separation documents — pure helpers for DocumentsSection (matches the backend
// SeparationDocumentSerializer / SeparationDocumentCreateSerializer).

export interface SeparationDocTypeOption {
  value: string;
  label: string;
}

export const SEPARATION_DOC_TYPES: SeparationDocTypeOption[] = [
  { value: "relieving_letter",     label: "Relieving Letter" },
  { value: "experience_letter",    label: "Experience Letter" },
  { value: "full_final_statement", label: "Full & Final Statement" },
  { value: "resignation_letter",   label: "Resignation Letter" },
  { value: "nda",                  label: "NDA / Undertaking" },
  { value: "other",                label: "Other" },
];

// Company-issued exit documents are uploaded by HR / approvers only.
const EMPLOYEE_DOC_TYPES = new Set(["resignation_letter", "nda", "other"]);

export function docTypeOptions(canApprove: boolean): SeparationDocTypeOption[] {
  return canApprove ? SEPARATION_DOC_TYPES : SEPARATION_DOC_TYPES.filter(o => EMPLOYEE_DOC_TYPES.has(o.value));
}

/** Upload body: the backend reads the file from `file` and the type from `document_type`. */
export function documentUploadBody(file: File, documentType: string): FormData {
  const fd = new FormData();
  fd.append("file", file);
  fd.append("document_type", documentType);
  return fd;
}

/** File name from the download URL (signed URLs carry a query string). */
export function docFileName(url?: string | null): string {
  if (!url) return "";
  const path = url.split(/[?#]/)[0];
  const last = path.substring(path.lastIndexOf("/") + 1);
  try { return decodeURIComponent(last); } catch { return last; }
}
