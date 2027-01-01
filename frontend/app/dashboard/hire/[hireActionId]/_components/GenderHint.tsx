"use client";

import { useT } from "@/hooks/useI18n";

/** Under the gender: says that it came from the name and wants checking, or that the name does not tell. */
export default function GenderHint({ isFromName, isNameUnclear }: { isFromName: boolean; isNameUnclear: boolean }) {
  const t = useT();
  if (!isFromName && !isNameUnclear) return null;
  return (
    <div className="hint" role="status">
      <i className={`ti ${isFromName ? "ti-sparkles" : "ti-info-circle"}`} aria-hidden="true" style={{ color: isFromName ? "var(--ai-ink, var(--brand))" : undefined }} />{" "}
      {isFromName ? t("Filled in from the name. Please check it.") : t("The name alone does not tell. Please choose.")}
    </div>
  );
}
