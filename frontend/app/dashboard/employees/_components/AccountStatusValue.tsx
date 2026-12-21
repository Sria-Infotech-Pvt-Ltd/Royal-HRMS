"use client";

// The employee record's Account status: sign-in access, kept apart from the employment Status above it. Account
// administrators also see who disabled it, when and why (the server sends those details only to them).

import { useT } from "@/hooks/useI18n";
import { formatDateTime } from "@/lib/formatDate";
import type { AccountAccessDetails } from "@/types/accountAccess";

interface Props {
  loginDisabled?: boolean;
  details?: AccountAccessDetails;
}

export default function AccountStatusValue({ loginDisabled, details }: Props) {
  const t = useT();
  const isDisabled = details?.login_disabled ?? loginDisabled === true;
  return (
    <span style={{ display: "inline-flex", flexDirection: "column", alignItems: "flex-end", gap: 3 }}>
      <span className={`chip ${isDisabled ? "crit" : "ok"}`}>{isDisabled ? t("Disabled") : t("Enabled")}</span>
      {isDisabled && details?.login_disabled_at && (
        <span style={{ fontSize: 11.5, fontWeight: 500, color: "var(--muted)", textAlign: "right" }}>
          {t("Disabled by {name} on {date}", { name: details.login_disabled_by_name ?? t("an administrator"), date: formatDateTime(details.login_disabled_at) })}
          {details.login_disabled_reason && <><br />{t("Reason: {reason}", { reason: details.login_disabled_reason })}</>}
        </span>
      )}
      {!isDisabled && details?.temporary_password_pending && (
        <span style={{ fontSize: 11.5, fontWeight: 500, color: "var(--warn)" }}>{t("Temporary password: must be changed at next sign-in")}</span>
      )}
    </span>
  );
}
