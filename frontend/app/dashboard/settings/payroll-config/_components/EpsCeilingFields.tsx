"use client";

// Payroll Configuration > Payroll Run Settings: the EPS (pension) wage ceiling, a dated setting kept separate from the
// PF wage ceiling. EPS = 8.33% of PF wages up to this ceiling; the rest of the employer's PF goes to EPF. Only a settings
// admin may change it (the server refuses anyone else), and a new ceiling must start after the last released payroll.

import { useT } from "@/hooks/useI18n";
import DateInput from "@/components/shared/DateInput";

interface Props {
  ceiling: string;
  effectiveFrom: string;
  canEdit: boolean;
  onCeilingChange: (ceiling: string) => void;
  onEffectiveFromChange: (isoDate: string) => void;
}

const FIELD_CLASS = "w-full rounded-lg border border-[var(--outline-v)] text-sm px-3 py-2 text-[var(--on-bg)] focus:outline-none focus:ring-2 focus:ring-[var(--primary-c)] disabled:opacity-60";

export default function EpsCeilingFields({ ceiling, effectiveFrom, canEdit, onCeilingChange, onEffectiveFromChange }: Props) {
  const t = useT();
  return (
    <div className="mt-4 grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-4">
      <div>
        <label htmlFor="eps-wage-ceiling" className="block text-[12px] font-semibold mb-1" style={{ color: "var(--on-bg)" }}>
          {t("EPS Wage Ceiling (₹)")}
        </label>
        <div className="text-[11px] mb-2" style={{ color: "var(--outline)" }}>{t("Pension wages cap, separate from the PF wage ceiling")}</div>
        <input
          id="eps-wage-ceiling"
          type="number" step="0.01" min={1}
          disabled={!canEdit}
          value={ceiling}
          onChange={event => onCeilingChange(event.target.value)}
          className={FIELD_CLASS}
        />
      </div>
      <div>
        <label htmlFor="eps-wage-ceiling-from" className="block text-[12px] font-semibold mb-1" style={{ color: "var(--on-bg)" }}>
          {t("EPS Ceiling Effective From")}
        </label>
        <div className="text-[11px] mb-2" style={{ color: "var(--outline)" }}>{t("Must be after the last released payroll")}</div>
        <DateInput id="eps-wage-ceiling-from" className={FIELD_CLASS} disabled={!canEdit}
          value={effectiveFrom} onChange={onEffectiveFromChange} />
      </div>
      {!canEdit && (
        <p className="sm:col-span-2 self-end text-[11px]" style={{ color: "var(--outline)" }}>
          {t("Only a settings administrator can change the EPS wage ceiling.")}
        </p>
      )}
    </div>
  );
}
