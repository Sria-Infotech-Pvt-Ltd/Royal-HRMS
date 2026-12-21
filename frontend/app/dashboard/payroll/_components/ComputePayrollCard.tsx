"use client";

import { useT } from "@/hooks/useI18n";
import type { PayrollEmployeeSelection } from "@/types/payroll";

interface Props {
  selection: PayrollEmployeeSelection | null;
  selectedCount: number;
  processing: boolean;
  processErr: string | null;
  onCompute: () => void;
  onBack: () => void;
}

/** The first calculation of a cycle: who it covers (chosen on the Employees step) and the Compute button. */
export default function ComputePayrollCard({ selection, selectedCount, processing, processErr, onCompute, onBack }: Props) {
  const t = useT();
  return (
    <div className="card">
      <div className="card-body" style={{ textAlign: "center", padding: "40px 20px" }}>
        <i className="ti ti-calculator" style={{ fontSize: 44, color: "var(--primary)", display: "block", marginBottom: 12 }} />
        <h3 style={{ marginBottom: 8, color: "var(--on-bg)" }}>{t("Compute Payroll")}</h3>
        <p style={{ color: "var(--on-variant)", marginBottom: 20, maxWidth: 440, margin: "0 auto 20px" }}>
          {t("This will calculate salaries for all eligible employees using their CTC, salary structure, and statutory rules for each branch.")}
        </p>

        {selection && (
          <div style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 10, marginBottom: 20 }}>
            <span className="badge badge-info">
              <i className="ti ti-users" /> {t("Selected: {selected} of {total} employees", { selected: selectedCount, total: selection.total })}
            </span>
            <button className="btn btn-ghost btn-sm" type="button" onClick={onBack}>
              <i className="ti ti-edit" /> {t("Change")}
            </button>
          </div>
        )}

        {processErr && (
          <div className="alert alert-error" style={{ marginBottom: 16, textAlign: "left" }}>
            <i className="ti ti-alert-circle" />
            <span>{processErr}</span>
          </div>
        )}

        {selection && selectedCount === 0 && (
          <div className="alert alert-warn" style={{ marginBottom: 16, textAlign: "left" }}>
            <i className="ti ti-alert-triangle" />
            <span>{t("Select at least one employee to process.")}</span>
          </div>
        )}

        <button
          className="btn btn-filled"
          onClick={onCompute}
          // A choice that leaves nobody selected cannot be calculated; with no choice made the server takes everyone.
          disabled={processing || (selection !== null && selectedCount === 0)}
          style={{ minWidth: 180 }}
        >
          {processing
            ? <><i className="ti ti-loader-2 animate-spin" /> {t("Computing…")}</>
            : <><i className="ti ti-calculator" /> {t("Compute Salaries")}</>}
        </button>
      </div>
    </div>
  );
}
