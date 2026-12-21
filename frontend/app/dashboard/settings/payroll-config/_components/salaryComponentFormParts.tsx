import type { ReactNode } from "react";
import type { SalaryComponent } from "@/types/payroll";

type CalculationType = SalaryComponent["calculation_type"];

/** The calculation choices offered when adding or editing a component; labels are English source text for t(). */
export const CALCULATION_OPTIONS: { value: CalculationType; label: string }[] = [
  { value: "percentage_of_ctc",           label: "% of CTC" },
  { value: "percentage_of_basic",         label: "% of Basic" },
  { value: "percentage_of_basic_plus_da", label: "% of Basic + DA" },
  { value: "percentage_of_gross",         label: "% of Gross" },
  { value: "fixed",                       label: "Fixed Amount" },
  { value: "fixed_annual",                label: "Fixed Annual Amount" },
  { value: "balance_to_ctc",              label: "Balances earnings to CTC" },
  { value: "metro_hra_of_basic",          label: "Metro HRA (50%/40% of Basic)" },
];

/** Calculations that work the amount out themselves, so the value field is not used. */
export const VALUE_FREE_CALCULATIONS: CalculationType[] = ["metro_hra_of_basic", "balance_to_ctc"];

const PERCENT_CALCULATIONS: CalculationType[] = ["percentage_of_ctc", "percentage_of_basic", "percentage_of_basic_plus_da", "percentage_of_gross"];

/** The English label of the value field for a calculation (source text for t()). */
export function componentValueLabel(calculation: CalculationType): string {
  if (calculation === "fixed") return "Amount (₹)";
  if (calculation === "fixed_annual") return "Annual amount (₹)";
  return "Percentage (%)";
}

type WageTreatment = NonNullable<SalaryComponent["wage_treatment"]>;

/** How an earning counts toward statutory wages (backend WAGE_TREATMENT_CHOICES); labels are English source text for t(). */
export const WAGE_TREATMENT_OPTIONS: { value: WageTreatment; label: string }[] = [
  { value: "",         label: "Usual treatment for this name" },
  { value: "wages",    label: "Part of statutory wages" },
  { value: "excluded", label: "Excluded allowance (counts toward the 50% limit)" },
];

// The payroll engine finds these components by name (backend ENGINE_NAMED_COMPONENTS), so the server refuses to rename
// them. Locking the field here only saves the person a refused save.
const ENGINE_NAMED_COMPONENTS = ["basic", "hra", "da", "dearness allowance", "special allowance"];

export function isEngineNamedComponent(name: string): boolean {
  return ENGINE_NAMED_COMPONENTS.includes(name.trim().toLowerCase());
}

/** The English message for an unusable value, or null when it can be saved. */
export function componentValueProblem(calculation: CalculationType, rawValue: string): string | null {
  if (VALUE_FREE_CALCULATIONS.includes(calculation)) return null;
  const value = Number(rawValue);
  if (rawValue === "" || Number.isNaN(value) || value < 0) return "Enter a non-negative value.";
  if (PERCENT_CALCULATIONS.includes(calculation) && value > 100) return "Percentage cannot exceed 100.";
  return null;
}

/** The server's reason for a refused request (clientApi puts it in `message`), or the fallback. */
export function serverMessage(err: unknown, fallback: string): string {
  const message = (err as { message?: unknown } | null)?.message;   // clientApi's normalised error shape
  return typeof message === "string" && message ? message : fallback;
}

interface FieldProps {
  label: string;
  children: ReactNode;
  required?: boolean;
}

export function Field({ label, children, required }: FieldProps) {
  return (
    <div>
      <label className="block text-[12px] font-semibold text-[var(--on-bg)] mb-1.5">
        {label}{required && <span className="text-[var(--error)] ml-0.5">*</span>}
      </label>
      {children}
    </div>
  );
}

/** The date of a component's baseline settings (backend BASELINE_EFFECTIVE_FROM): in force since before any payroll. */
export const BASELINE_EFFECTIVE_FROM = "1900-01-01";

/** True when `date` (YYYY-MM-DD) falls inside payroll already sent to employees or paid. */
export function isInReleasedPayroll(date: string, releasedUntil: string): boolean {
  return date !== "" && releasedUntil !== "" && date <= releasedUntil;
}

/** A warning for an effective date inside released payroll: allowed, but those payslips stay as issued. */
export function ReleasedPayrollNote({ date, releasedUntil, text }: { date: string; releasedUntil: string; text: string }) {
  if (!isInReleasedPayroll(date, releasedUntil)) return null;
  return (
    <p role="status" className="mt-1.5 flex items-start gap-1.5 rounded-lg bg-[var(--warn-c)] px-2.5 py-2 text-[11px] leading-relaxed text-[var(--warn)]">
      <i className="ti ti-alert-triangle mt-px" aria-hidden="true" />
      <span>{text}</span>
    </p>
  );
}

/** An error shown inside an open modal, where the page's own message banner would be hidden behind the overlay. */
export function ModalError({ text }: { text: string | null | undefined }) {
  if (!text) return null;
  return (
    <div role="alert" className="px-3 py-2 rounded-lg text-[13px] font-medium bg-[var(--error-c)] text-[var(--error)]">
      {text}
    </div>
  );
}
