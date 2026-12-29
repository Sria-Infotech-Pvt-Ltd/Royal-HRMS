"use client";

// Payroll Configuration > Payroll Run Settings: the payroll committee (L1) check on calculated pay. Only a settings admin may change
// it; the server refuses anyone else (a payroll admin must not be able to switch off the check on their own payroll run).

import { useT } from "@/hooks/useI18n";

const MAX_REQUIRED_APPROVALS = 10;

interface Props {
  isEnabled: boolean;
  requiredApprovals: number;
  isSeparateRelease: boolean;
  canEdit: boolean;
  onEnabledChange: (isEnabled: boolean) => void;
  onRequiredApprovalsChange: (count: number) => void;
  onSeparateReleaseChange: (isRequired: boolean) => void;
}

export default function CommitteeApprovalSettings({ isEnabled, requiredApprovals, isSeparateRelease, canEdit, onEnabledChange, onRequiredApprovalsChange, onSeparateReleaseChange }: Props) {
  const t = useT();
  return (
    <div className="px-5 py-5 border-b border-[var(--outline-v)]">
      <div className="text-[12px] font-bold uppercase tracking-wider mb-3" style={{ color: "var(--on-variant)" }}>{t("Payroll Committee Approval")}</div>
      <div className="flex items-center justify-between py-3 px-4 rounded-xl" style={{ background: "var(--bg-low)" }}>
        <div>
          <div className="text-[13px] font-semibold" style={{ color: "var(--on-bg)" }}>{t("Committee approves calculated payroll")}</div>
          <div className="text-[11px] mt-0.5" style={{ color: "var(--outline)" }}>
            {t("Payslips cannot be dispatched until the payroll committee approves. Members hold the Payroll committee permission; whoever calculated the payroll cannot approve it.")}
          </div>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={isEnabled}
          aria-label={t("Committee approves calculated payroll")}
          disabled={!canEdit}
          onClick={() => onEnabledChange(!isEnabled)}
          className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors disabled:opacity-50 ${isEnabled ? "bg-[color:var(--primary)]" : "bg-[color:var(--bg-high)] border border-[color:var(--outline)]"}`}
        >
          <span className={`inline-block h-4 w-4 rounded-full shadow transition-transform ${isEnabled ? "translate-x-6" : "translate-x-1"}`} style={{ background: "var(--surface)" }} />
        </button>
      </div>
      {isEnabled && (
        <div className="mt-4 max-w-xs">
          <label htmlFor="committee-required-approvals" className="block text-[12px] font-semibold mb-1" style={{ color: "var(--on-bg)" }}>
            {t("Approvals needed")}
          </label>
          <div className="text-[11px] mb-2" style={{ color: "var(--outline)" }}>{t("How many different committee members must approve each payroll")}</div>
          <input
            id="committee-required-approvals"
            type="number"
            min={1}
            max={MAX_REQUIRED_APPROVALS}
            disabled={!canEdit}
            value={requiredApprovals}
            onChange={event => onRequiredApprovalsChange(Number(event.target.value))}
            className="w-full rounded-lg border border-[var(--outline-v)] text-sm px-3 py-2 text-[var(--on-bg)] focus:outline-none focus:ring-2 focus:ring-[var(--primary-c)] disabled:opacity-60"
          />
        </div>
      )}
      <div className="flex items-center justify-between py-3 px-4 rounded-xl mt-3" style={{ background: "var(--bg-low)" }}>
        <div>
          <div className="text-[13px] font-semibold" style={{ color: "var(--on-bg)" }}>{t("A different person releases the pay")}</div>
          <div className="text-[11px] mt-0.5" style={{ color: "var(--outline)" }}>
            {t("Whoever created or calculated a payroll cannot also confirm its salary transfer or mark it paid.")}
          </div>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={isSeparateRelease}
          aria-label={t("A different person releases the pay")}
          disabled={!canEdit}
          onClick={() => onSeparateReleaseChange(!isSeparateRelease)}
          className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors disabled:opacity-50 ${isSeparateRelease ? "bg-[color:var(--primary)]" : "bg-[color:var(--bg-high)] border border-[color:var(--outline)]"}`}
        >
          <span className={`inline-block h-4 w-4 rounded-full shadow transition-transform ${isSeparateRelease ? "translate-x-6" : "translate-x-1"}`} style={{ background: "var(--surface)" }} />
        </button>
      </div>
      {!canEdit && (
        <p className="text-[11px] mt-3" style={{ color: "var(--outline)" }}>{t("Only a settings administrator can change payroll committee approval.")}</p>
      )}
    </div>
  );
}
