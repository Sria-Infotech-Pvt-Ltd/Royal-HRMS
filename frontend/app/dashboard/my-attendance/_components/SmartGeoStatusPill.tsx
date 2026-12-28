"use client";

// The day's status in plain words, as a coloured tag. The wording is the server's status, never worked out here.
import { useT } from "@/hooks/useI18n";
import type { SmartGeoHistoryStatus } from "@/types/smartGeoHistory";

interface SmartGeoStatusPillProps {
  status: SmartGeoHistoryStatus;
}

export default function SmartGeoStatusPill({ status }: SmartGeoStatusPillProps) {
  const t = useT();
  switch (status) {
    case "COMPLETED": return <span className="badge badge-success">{t("Completed")}</span>;
    case "IN_PROGRESS": return <span className="badge badge-info">{t("In progress")}</span>;
    case "ON_BREAK": return <span className="badge badge-info">{t("On a break")}</span>;
    case "PENDING_VERIFICATION": return <span className="badge badge-warn">{t("Pending verification")}</span>;
    case "INCOMPLETE": return <span className="badge badge-warn">{t("Incomplete")}</span>;
    case "REJECTED": return <span className="badge badge-error">{t("Rejected")}</span>;
    default: return <span className="badge badge-neutral">{t("No recorded events")}</span>;
  }
}
