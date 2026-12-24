"use client";

import { useT } from "@/hooks/useI18n";

interface PunchBlockedNoteProps {
  /** Names of the requirements still stopping attendance. */
  labels: string[];
  /** The note sits on the dark top banner, so it is drawn in light text there. */
  isOnDark?: boolean;
}

/** Says why Punch in / Punch out is switched off while a "before marking attendance" requirement is unmet. */
export default function PunchBlockedNote({ labels, isOnDark = false }: PunchBlockedNoteProps) {
  const t = useT();
  if (labels.length === 0) return null;
  return (
    <p role="status" style={{ margin: "0 0 12px", fontSize: 12.5, fontWeight: 600, color: isOnDark ? "#fff" : "var(--error)" }}>
      <i className="ti ti-lock" aria-hidden="true" /> {t("Clock-in is paused until you finish: {items}", { items: labels.join(", ") })}
    </p>
  );
}
