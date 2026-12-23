"use client";

import { useRouter } from "next/navigation";
import { useT } from "@/hooks/useI18n";
import RequirementsScreen from "./_components/RequirementsScreen";

export default function AttendanceRequirementsSettingsPage() {
  const router = useRouter();
  const t = useT();

  return (
    <>
      <div className="page-header">
        <div>
          <div className="page-title">{t("Requirements before marking attendance")}</div>
          <div className="page-sub">{t("Choose what each employee must finish before they can mark attendance")}</div>
        </div>
        <div className="page-actions">
          <button className="btn btn-ghost" onClick={() => router.push("/dashboard/settings")}>
            <i className="ti ti-arrow-left" /> {t("Back")}
          </button>
        </div>
      </div>

      <RequirementsScreen />
    </>
  );
}
