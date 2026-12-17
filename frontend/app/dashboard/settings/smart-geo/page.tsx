"use client";

import { useRouter } from "next/navigation";
import { useT } from "@/hooks/useI18n";
import SmartGeoScreen from "./_components/SmartGeoScreen";

export default function SmartGeoSettingsPage() {
  const router = useRouter();
  const t = useT();

  return (
    <>
      <div className="page-header">
        <div>
          <div className="page-title">{t("Smart Geo Attendance")}</div>
          <div className="page-sub">{t("Choose who Smart Geo records arrival and leaving for, and manage their phones")}</div>
        </div>
        <div className="page-actions">
          <button className="btn btn-ghost" onClick={() => router.push("/dashboard/settings")}>
            <i className="ti ti-arrow-left" /> {t("Back")}
          </button>
        </div>
      </div>

      <SmartGeoScreen />
    </>
  );
}
