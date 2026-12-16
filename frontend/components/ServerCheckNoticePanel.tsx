"use client";

// The updated Face ID notice (v3), shown once before the punch camera to someone registered under the older notice
// while the server face check is on (hooks/useServerCheckNoticeGate.ts). One tap: Agree, or "Not now" - either way the
// punch carries on; until they agree their face picture is not sent and the server check skips them.
import { useT } from "@/hooks/useI18n";
import { employeeConsentNotice } from "@/lib/faceApi/consentNotice";

interface ServerCheckNoticePanelProps {
  onAgree: () => void;
  onNotNow: () => void;
}

export default function ServerCheckNoticePanel({ onAgree, onNotNow }: ServerCheckNoticePanelProps) {
  const t = useT();
  return (
    <div className="flex flex-col py-2 px-1">
      <div className="flex items-start gap-3 mb-4">
        <div
          className="w-10 h-10 rounded-full flex items-center justify-center flex-shrink-0"
          style={{ background: "color-mix(in srgb, var(--brand) 8%, transparent)" }}
        >
          <i className="ti ti-shield-lock" style={{ fontSize: 18, color: "var(--primary)" }} />
        </div>
        <div>
          <h3 className="text-base font-bold mb-1" style={{ color: "var(--on-bg)" }}>
            {t("Updated Face ID notice")}
          </h3>
          <p className="text-sm mb-2" style={{ color: "var(--on-bg)" }}>
            {t("Face ID now also checks one small picture of your face on the company's server when you punch. Please read the updated notice. You do not need to register again.")}
          </p>
          <p className="text-sm leading-relaxed" style={{ color: "var(--on-variant)" }}>
            {employeeConsentNotice(true)}
          </p>
        </div>
      </div>
      <div className="flex justify-end gap-3">
        <button className="btn btn-outline btn-sm" suppressHydrationWarning onClick={onNotNow} type="button">
          {t("Not now")}
        </button>
        <button className="btn btn-filled btn-sm" suppressHydrationWarning onClick={onAgree} type="button">
          {t("Agree")}
        </button>
      </div>
    </div>
  );
}
