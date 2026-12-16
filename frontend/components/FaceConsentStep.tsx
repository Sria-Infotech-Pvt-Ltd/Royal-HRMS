"use client";

// The consent screen of a Face ID registration (hooks/useConsentStep.ts): the notice to agree to, with a short line
// above it when the server asked for the updated notice to be read again.
import FaceConsentPanel from "@/components/FaceConsentPanel";
import { useT } from "@/hooks/useI18n";
import type { ConsentStep } from "@/hooks/useConsentStep";

interface FaceConsentStepProps {
  step: ConsentStep;
  onCancel: () => void;
}

export default function FaceConsentStep({ step, onCancel }: FaceConsentStepProps) {
  const t = useT();
  return (
    <>
      {step.isOutdated && (
        <p role="status" className="text-sm mb-3 p-3 rounded-lg" style={{ background: "rgba(234,179,8,0.12)", color: "#92400e" }}>
          {t("The Face ID notice has been updated. Please read it and agree again to continue.")}
        </p>
      )}
      <FaceConsentPanel noticeText={step.notice.text} onAcknowledge={step.agree} onCancel={onCancel} />
    </>
  );
}
