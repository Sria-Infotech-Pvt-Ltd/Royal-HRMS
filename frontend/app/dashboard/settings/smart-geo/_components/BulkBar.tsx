"use client";

// Shown while people are ticked: turn them all on or off in one go, or clear the ticks.
import { useT } from "@/hooks/useI18n";

interface BulkBarProps {
  count: number;
  canTurnOn: boolean;
  onTurnOn: () => void;
  onTurnOnWithCodes: () => void;
  onTurnOff: () => void;
  onClear: () => void;
}

/** Each code is one email sent while HR waits, so the server accepts this many people at a time. */
export const MAX_CODE_EMAILS = 50;

export default function BulkBar({ count, canTurnOn, onTurnOn, onTurnOnWithCodes, onTurnOff, onClear }: BulkBarProps) {
  const t = useT();
  if (count === 0) return null;
  return (
    <div className="alert" role="status" style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
      <strong>{t("{count} selected", { count })}</strong>
      <button className="btn btn-filled" onClick={onTurnOn} disabled={!canTurnOn}>{t("Turn on for selected")}</button>
      <button
        className="btn btn-filled" onClick={onTurnOnWithCodes} disabled={!canTurnOn || count > MAX_CODE_EMAILS}
        title={count > MAX_CODE_EMAILS ? t("Email codes works for up to 50 people at a time.") : undefined}
      >{t("Turn on and email codes")}</button>
      <button className="btn btn-ghost" onClick={onTurnOff}>{t("Turn off for selected")}</button>
      <button className="btn btn-ghost" onClick={onClear}>{t("Clear")}</button>
    </div>
  );
}
