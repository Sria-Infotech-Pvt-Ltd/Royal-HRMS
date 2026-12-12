"use client";

// Run Payroll > Approval. Pay does not depend on attendance, so nothing is signed off before calculation: a run is ready to
// calculate as soon as it is created, and the wizard passes this stage on its own. The stage stays in the stepper so every run
// keeps the same stages; the payroll committee's review of the calculated pay, when enabled, comes after Validation.

import { useT } from "@/hooks/useI18n";

interface Props {
  onNext: () => void;
  onBack: () => void;
}

export default function PayrollReadyStep({ onNext, onBack }: Props) {
  const t = useT();
  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title"><i className="ti ti-user-check" /> {t("Approval")}</div>
        <span className="badge badge-success"><i className="ti ti-check" /> {t("Ready to Calculate")}</span>
      </div>
      <div style={{ padding: "20px 24px", display: "flex", gap: 14, alignItems: "flex-start" }}>
        <i className="ti ti-file-dollar" aria-hidden="true" style={{ fontSize: 28, color: "var(--primary)" }} />
        <div>
          <div style={{ fontWeight: 600, fontSize: 14, marginBottom: 4 }}>{t("No approval needed at this stage")}</div>
          <p style={{ margin: 0, fontSize: 14, lineHeight: 1.6, color: "var(--on-variant)" }}>
            {t("No approval is needed before calculation. Salaries are calculated from each employee's approved Salary Setup.")}
          </p>
        </div>
      </div>
      <div style={{ padding: "16px 20px", borderTop: "1px solid var(--outline-v)", display: "flex", justifyContent: "flex-end", gap: 10 }}>
        <button className="btn btn-ghost" type="button" onClick={onBack}><i className="ti ti-arrow-left" /> {t("Back")}</button>
        <button className="btn btn-filled" type="button" onClick={onNext}>{t("Continue")} <i className="ti ti-arrow-right" /></button>
      </div>
    </div>
  );
}
