"use client";

import { useRouter } from "next/navigation";
import { useT } from "@/hooks/useI18n";
import { useAdminSwitches } from "@/hooks/useAdminSwitches";
import { API } from "@/lib/api/endpoints";
import type { FaceCaptureSwitchesAdmin } from "@/types/featureSwitches";
import AttendanceSettings from "@/app/dashboard/attendance/_components/AttendanceSettings";
import FaceUpgradeSwitchesCard from "@/app/dashboard/attendance/_components/FaceUpgradeSwitchesCard";

export default function AttendanceConfigPage() {
  const router = useRouter();
  const t = useT();
  // The Face ID upgrade switches are a draft until the page's "Save All" (shared with the attendance rules above them).
  const faceSwitches = useAdminSwitches<FaceCaptureSwitchesAdmin>(API.attendance.faceCaptureSwitchesAdmin);

  return (
    <>
      <div className="page-header">
        <div>
          <div className="page-title">{t("Attendance Rules")}</div>
          <div className="page-sub">{t("Shift timings, late marks, overtime and absence alerts")}</div>
        </div>
        <div className="page-actions">
          <button className="btn btn-ghost" onClick={() => router.push("/dashboard/settings")}>
            <i className="ti ti-arrow-left" /> {t("Back")}
          </button>
        </div>
      </div>

      <AttendanceSettings
        companion={{
          content: <FaceUpgradeSwitchesCard switches={faceSwitches} />,
          isBusy: faceSwitches.isSaving,
          save: faceSwitches.save,
          discard: faceSwitches.discard,
        }}
      />
    </>
  );
}
