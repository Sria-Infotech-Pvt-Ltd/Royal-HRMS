"use client";

import { useT } from "@/hooks/useI18n";
import { formatDate } from "@/lib/formatDate";
import { STATUS_CHIPS, STATUS_LABELS } from "@/lib/positionChange";
import type { PositionChangeStatus } from "@/types/positionChange";

interface Props {
  status: PositionChangeStatus;
  /** Approved, but the effective date has not come yet: the employee still holds the old position. */
  isScheduled?: boolean;
  effectiveDate?: string | null;
}

export default function PositionChangeStatusChip({ status, isScheduled = false, effectiveDate }: Props) {
  const t = useT();
  return (
    <>
      <span className={`chip ${STATUS_CHIPS[status]}`}>{t(STATUS_LABELS[status])}</span>
      {isScheduled && effectiveDate && <div className="pcr-sub">{t("Starts {date}", { date: formatDate(effectiveDate) })}</div>}
    </>
  );
}
