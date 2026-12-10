"use client";

import { useRouter } from "next/navigation";
import { useT } from "@/hooks/useI18n";
import VoiceAssistantSwitchesCard from "./_components/VoiceAssistantSwitchesCard";

export default function VoiceAssistantSettingsPage() {
  const router = useRouter();
  const t = useT();

  return (
    <>
      <div className="page-header">
        <div>
          <div className="page-title">{t("Voice Assistant")}</div>
          <div className="page-sub">{t("Turn the AI voice assistant and live speech on or off")}</div>
        </div>
        <div className="page-actions">
          <button className="btn btn-ghost" onClick={() => router.push("/dashboard/settings")}>
            <i className="ti ti-arrow-left" /> {t("Back")}
          </button>
        </div>
      </div>

      <VoiceAssistantSwitchesCard />
    </>
  );
}
