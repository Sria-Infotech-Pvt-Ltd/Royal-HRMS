"use client";

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import clientApi from "@/lib/clientApi";
import { parseApiError } from "@/lib/apiError";
import { API } from "@/lib/api/endpoints";
import type { PendingBank, RevealedNumbers } from "@/types/idsAndBank";
import { Row, titleCase } from "./EmployeeDrawerParts";

interface Props {
  employeeCode: string;
  pending: PendingBank | null;
  revealed: RevealedNumbers | null;
  onDecided: () => void;
}

/** The bank details an employee asked for, and HR's decision about them. Until then payroll uses the earlier ones. */
export default function PendingBankReview({ employeeCode, pending, revealed, onDecided }: Props) {
  const t = useT();
  const [isDeciding, setIsDeciding] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function decide(decision: "approve" | "reject") {
    setIsDeciding(true);
    setError(null);
    try {
      await clientApi.post(API.employees.bankChangeReview(employeeCode, decision), pending?.requested_at ? { requested_at: pending.requested_at } : {});
      onDecided();
    } catch (err: unknown) {
      setError(parseApiError(err, t("Failed to record decision.")).message);
    } finally {
      setIsDeciding(false);
    }
  }

  return (
    <div style={{ marginTop: 8, padding: "0.75rem", borderRadius: 10, background: "var(--warn-bg)", color: "var(--warn)", fontSize: 12 }}>
      <div style={{ marginBottom: 8 }}>
        {t("This employee submitted a bank detail change awaiting your review — their previous details remain active for payroll until you decide.")}
      </div>
      {pending && (
        <div className="kvlist" style={{ marginBottom: 10 }}>
          <Row mono label={t("New {field}", { field: t("Bank account") })} value={revealed?.pending_account_number || pending.account_number_masked} />
          <Row mono label={t("New {field}", { field: t("IFSC") })} value={revealed?.pending_ifsc_code || pending.ifsc_code_masked} />
          <Row label={t("Bank name")} value={pending.bank_name} />
          <Row label={t("Bank branch")} value={pending.bank_branch_name} />
          <Row label={t("Account holder name")} value={pending.account_holder_name} />
          <Row label={t("Account type")} value={titleCase(pending.account_type)} />
        </div>
      )}
      {error && <div role="alert" style={{ color: "var(--crit)", marginBottom: 8 }}>{error}</div>}
      <div style={{ display: "flex", gap: 8 }}>
        <button type="button" className="rvbtn pri" disabled={isDeciding} onClick={() => decide("approve")}>
          <i className={`ti ${isDeciding ? "ti-loader-2 animate-spin" : "ti-check"}`} aria-hidden="true" /> {t("Approve")}
        </button>
        <button type="button" className="rvbtn" disabled={isDeciding} onClick={() => decide("reject")}>
          <i className="ti ti-x" aria-hidden="true" /> {t("Reject")}
        </button>
      </div>
    </div>
  );
}
