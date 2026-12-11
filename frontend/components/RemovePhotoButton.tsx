"use client";

// "Remove current photo" as a proper destructive action: a soft red pill with a bin icon that asks for a one-step confirmation before the
// photo is actually removed, so a stray click cannot delete someone's picture.

import { useState } from "react";
import { useT } from "@/hooks/useI18n";

interface RemovePhotoButtonProps {
  isBusy: boolean;
  onConfirm: () => void;
}

const DANGER_SOFT = "color-mix(in srgb, var(--error) 10%, transparent)";
const DANGER_BORDER = "color-mix(in srgb, var(--error) 35%, transparent)";

export default function RemovePhotoButton({ isBusy, onConfirm }: RemovePhotoButtonProps) {
  const t = useT();
  const [isAsking, setIsAsking] = useState(false);

  if (isAsking || isBusy) {
    return (
      <div
        role="alertdialog" aria-label={t("Remove your current photo?")}
        className="flex flex-col items-center gap-2 rounded-xl px-4 py-3 text-center"
        style={{ background: DANGER_SOFT, border: `1px solid ${DANGER_BORDER}`, maxWidth: 320 }}
      >
        <div className="flex items-center gap-2 text-[13px] font-semibold" style={{ color: "var(--error)" }}>
          <i className="ti ti-alert-triangle text-[16px]" aria-hidden /> {t("Remove your current photo?")}
        </div>
        <p className="text-[12px]" style={{ color: "var(--on-variant)" }}>{t("This clears it from your profile, ID card and reports. You can add a new one any time.")}</p>
        <div className="flex gap-2">
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setIsAsking(false)} disabled={isBusy}>{t("Keep photo")}</button>
          <button
            type="button" onClick={onConfirm} disabled={isBusy}
            className="btn btn-sm"
            style={{ background: "var(--error)", color: "#fff", border: "1px solid var(--error)", fontWeight: 600, opacity: isBusy ? 0.7 : 1, cursor: isBusy ? "not-allowed" : "pointer" }}
          >
            <i className={isBusy ? "ti ti-loader-2 animate-spin" : "ti ti-trash"} aria-hidden />
            {isBusy ? t("Removing…") : t("Yes, remove")}
          </button>
        </div>
      </div>
    );
  }

  return (
    <button
      type="button" onClick={() => setIsAsking(true)}
      className="btn btn-sm"
      style={{ color: "var(--error)", background: DANGER_SOFT, border: `1px solid ${DANGER_BORDER}`, fontWeight: 600 }}
    >
      <i className="ti ti-trash" aria-hidden /> {t("Remove Current Photo")}
    </button>
  );
}
