"use client";

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import DateInput from "@/components/shared/DateInput";
import FieldError from "@/components/shared/FieldError";

interface Props {
  branchName: string;
  saving: boolean;
  dateError: string | null;
  onConfirm: (effectiveFrom: string, reason: string) => void;
  onCancel: () => void;
}

/** Reset to system defaults from a date. Recorded as a new dated revision: the history before it is kept. */
export default function PfResetPanel({ branchName, saving, dateError, onConfirm, onCancel }: Props) {
  const t = useT();
  const [effectiveFrom, setEffectiveFrom] = useState("");
  const [reason, setReason] = useState("");

  return (
    <div role="region" aria-labelledby="pf-reset-title"
      className="rounded-xl border border-[var(--warn)] bg-[var(--warn-c)] px-4 py-3 space-y-3">
      <div>
        <h4 id="pf-reset-title" className="text-[13px] font-semibold text-[var(--on-bg)]">{t("Reset to System Defaults")}</h4>
        <p className="text-[12px] text-[var(--on-variant)]">
          {t("From the date below, {branch} uses the system PF settings. Earlier payroll and the history are kept.", { branch: branchName })}
        </p>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor="pf-reset-date" className="field-label">{`${t("Effective From")} *`}</label>
          <DateInput id="pf-reset-date" className="field-input w-full" required value={effectiveFrom}
            onChange={setEffectiveFrom} disabled={saving} />
          <FieldError message={dateError} />
        </div>
        <div>
          <label htmlFor="pf-reset-reason" className="field-label">{t("Reason")}</label>
          <input id="pf-reset-reason" className="field-input w-full" maxLength={500} value={reason} disabled={saving}
            onChange={e => setReason(e.target.value)} />
        </div>
      </div>
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="btn-outline btn-sm" onClick={onCancel} disabled={saving}>{t("Cancel")}</button>
        <button type="button" className="btn-danger btn-sm" disabled={saving || !effectiveFrom}
          onClick={() => onConfirm(effectiveFrom, reason)}>
          {saving ? t("Saving…") : t("Reset to System Defaults")}
        </button>
      </div>
    </div>
  );
}
