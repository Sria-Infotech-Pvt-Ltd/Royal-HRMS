"use client";

import { useT } from "@/hooks/useI18n";
import type { NotificationSwitchStatus } from "@/types/notificationCatalog";

/** Inline status chip for a switch that depends on a server service. Never shows keys or paths: the server only sends a flag and a message. */
export default function FirebaseStatus({ status }: { status: NotificationSwitchStatus }) {
  const t = useT();
  if (status.configured) {
    return <div className="nt-note is-ok"><i className="ti ti-circle-check" /> {t("Firebase connected")}</div>;
  }
  return <div className="nt-note is-warn" role="status"><i className="ti ti-alert-triangle" /> {t(status.message ?? "Server push needs Firebase set up on the server")}</div>;
}
