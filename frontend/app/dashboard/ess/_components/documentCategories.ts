import type { DocumentCategory } from "@/hooks/useMyDocuments";

/** English labels; translated where they are shown. */
export const CATEGORY_OPTIONS: { value: DocumentCategory; label: string }[] = [
  { value: "identity",   label: "Identity" },
  { value: "education",  label: "Education" },
  { value: "employment", label: "Employment" },
  { value: "tax_proof",  label: "Tax proof" },
  { value: "benefits",   label: "Benefits" },
  { value: "other",      label: "Other" },
];
