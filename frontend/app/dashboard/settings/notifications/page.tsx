"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useT } from "@/hooks/useI18n";
import { useNotificationCatalog } from "@/hooks/useNotificationCatalog";
import NotificationGroups from "./_components/NotificationGroups";
import PageSkeleton from "./_components/PageSkeleton";
import "./_components/notifications.css";

export default function NotificationsConfigPage() {
  const router = useRouter();
  const t = useT();
  const { groups, loading, error, refetch, savingKey, setSwitch, setOption } = useNotificationCatalog();
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);

  function showToast(msg: string, ok = true) {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  }

  async function run(request: Promise<string | null>) {
    const failure = await request;
    if (failure === null) showToast(t("Notification settings updated"));
    else showToast(failure || t("Failed to update notification settings"), false);
  }

  return (
    <>
      {toast && (
        <div role="status" style={{ position: "fixed", top: 16, right: 20, zIndex: 9999, display: "flex", alignItems: "center", gap: 10, padding: "12px 18px", background: toast.ok ? "var(--success-c)" : "var(--error-c)", border: `1px solid ${toast.ok ? "var(--success)" : "var(--error)"}`, borderRadius: "var(--radius)", boxShadow: "var(--shadow-md)", fontSize: 13, color: toast.ok ? "var(--success)" : "var(--error)" }}>
          <i className={`ti ${toast.ok ? "ti-circle-check" : "ti-alert-circle"}`} style={{ fontSize: 16 }} />
          {toast.msg}
        </div>
      )}

      <div className="page-header">
        <div>
          <div className="page-title">{t("Notification Settings")}</div>
          <div className="page-sub">{t("Manage which HRMS notifications users receive.")}</div>
        </div>
        <div className="page-actions">
          <button className="btn btn-ghost" onClick={() => router.push("/dashboard/settings")} suppressHydrationWarning>
            <i className="ti ti-arrow-left" /> {t("Back")}
          </button>
        </div>
      </div>

      {loading && <PageSkeleton />}

      {!loading && error && (
        <div className="nt-state" role="alert">
          <i className="ti ti-cloud-off" />
          <h3>{t("Could not load the notification settings.")}</h3>
          <div style={{ marginBottom: 14 }}>{error}</div>
          <button className="btn btn-filled btn-sm" onClick={refetch} suppressHydrationWarning>{t("Retry")}</button>
        </div>
      )}

      {!loading && !error && groups.length === 0 && (
        <div className="nt-state">
          <i className="ti ti-bell-off" />
          <h3>{t("No notification settings are available.")}</h3>
          <div>{t("Settings appear here when a module offers them.")}</div>
        </div>
      )}

      {!loading && !error && (
        <NotificationGroups
          groups={groups} savingKey={savingKey}
          onSwitch={(key, value) => run(setSwitch(key, value))}
          onOption={(switchKey, key, value) => run(setOption(switchKey, key, value))}
        />
      )}

    </>
  );
}
