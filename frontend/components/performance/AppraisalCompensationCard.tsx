"use client";

// Current and revised CTC for an approved increment, exactly as the API worked them out (no figures are calculated
// here). The API sends them only to HR, approvers and salary managers in scope, and to the employee once the approved
// increment is published. Applying saves a new effective-dated salary record through Salary Setup; payroll itself is
// not touched.

import { confirmDialog } from "@/components/DialogProvider";
import { useT } from "@/hooks/useI18n";
import { formatDate } from "@/lib/formatDate";
import { formatPayAmount } from "@/lib/formatMoney";
import { formatScore } from "@/lib/performanceHub";
import type { CompensationFigures } from "@/types/appraisal";
import { Fact, FactGrid, Section } from "./AppraisalFacts";

interface Props {
  figures: CompensationFigures;
  canApply?: boolean;
  isApplying?: boolean;
  onApply?: () => void;
}

const money = (value: string | null): string => (value === null ? "" : formatPayAmount(value));

export default function AppraisalCompensationCard({ figures, canApply = false, isApplying = false, onApply }: Props) {
  const t = useT();
  const apply = async () => {
    const isConfirmed = await confirmDialog(t("Save the revised salary, effective {date}, as a new salary record for this employee? Payroll uses it from that date.", { date: formatDate(figures.effective_date) }));
    if (isConfirmed && onApply) onApply();
  };
  const increment = figures.approved_increment_percent
    ? t("{percent}% ({amount})", { percent: formatScore(figures.approved_increment_percent), amount: money(figures.approved_increment_amount) })
    : money(figures.approved_increment_amount);
  return (
    <Section
      title={t("Increment and revised CTC")} icon="ti-currency-rupee"
      aside={figures.applied ? <span className="badge badge-success">{t("Applied to salary")}</span> : null}
    >
      <FactGrid>
        <Fact label={t("CURRENT ANNUAL CTC")} value={money(figures.current_annual_ctc) || t("No salary set up")} />
        <Fact label={t("CURRENT MONTHLY CTC")} value={money(figures.current_monthly_ctc)} />
        <Fact label={t("APPROVED INCREMENT")} value={increment} />
        <Fact label={t("EFFECTIVE FROM")} value={figures.effective_date ? formatDate(figures.effective_date) : ""} />
        <Fact label={t("REVISED ANNUAL CTC")} value={money(figures.revised_annual_ctc)} />
        <Fact label={t("REVISED MONTHLY CTC")} value={money(figures.revised_monthly_ctc)} />
      </FactGrid>
      {canApply && !figures.applied && (
        <div className="appraisal-actions">
          <button type="button" className="btn btn-filled" onClick={apply} disabled={isApplying}>
            {isApplying ? t("Applying…") : <><i className="ti ti-device-floppy" /> {t("Apply to salary")}</>}
          </button>
        </div>
      )}
    </Section>
  );
}
