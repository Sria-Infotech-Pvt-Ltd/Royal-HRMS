"use client";

// Shown while people are ticked: turn them all on or off in one go, or clear the ticks.
import { useT } from "@/hooks/useI18n";

interface BulkBarProps {
  count: number;
  canTurnOn: boolean;
  onTurnOn: () => void;
  onTurnOff: () => void;
  onClear: () => void;
}

export default function BulkBar({ count, canTurnOn, onTurnOn, onTurnOff, onClear }: BulkBarProps) {
  const t = useT();
  if (count === 0) return null;
  return (
    <div className="alert" role="status" style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
      <strong>{t("{count} selected", { count })}</strong>
      <button className="btn btn-filled" onClick={onTurnOn} disabled={!canTurnOn}>{t("Turn on for selected")}</button>
      <button className="btn btn-ghost" onClick={onTurnOff}>{t("Turn off for selected")}</button>
      <button className="btn btn-ghost" onClick={onClear}>{t("Clear")}</button>
    </div>
  );
}
