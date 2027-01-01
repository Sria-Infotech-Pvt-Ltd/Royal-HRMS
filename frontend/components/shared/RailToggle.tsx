"use client";

import { useT } from "@/hooks/useI18n";

/** Folds the step list on the left to a strip of icons and back. */
export default function RailToggle({ isNarrow, onToggle }: { isNarrow: boolean; onToggle: () => void }) {
  const t = useT();
  const label = isNarrow ? t("Show the step names") : t("Fold the step list");
  return (
    <button type="button" className="rail-toggle" onClick={onToggle} aria-expanded={!isNarrow} aria-label={label} title={label}>
      <i className={`ti ${isNarrow ? "ti-layout-sidebar-left-expand" : "ti-layout-sidebar-left-collapse"}`} aria-hidden="true" />
    </button>
  );
}
