"use client";

// The note above the Push reminders group: reminders also need Firebase on the server, and what the server says now.
import { useT } from "@/hooks/useI18n";
import type { SmartGeoPushStatus } from "@/types/smartGeoRules";

export default function PushStatusNote({ status }: { status: SmartGeoPushStatus | null | undefined }) {
  const t = useT();
  return (
    <div className="alert" role="note" style={{ marginBottom: 12 }}>
      <i className="ti ti-info-circle" aria-hidden="true" />
      <span>
        {t("Server push reminders also need Firebase to be set up on the server; the status shows below")}
        {status && (
          <>
            <br />
            <strong>{status.configured ? t("Firebase is set up on the server") : t("Firebase is not set up on the server")}</strong>
            {" · "}
            <strong>{status.enabled ? t("Reminders are switched on") : t("Reminders are switched off")}</strong>
          </>
        )}
      </span>
    </div>
  );
}
