"use client";

// One Smart Geo day in plain words: first in, last out, how many times in and out, time inside and outside, and each stay.
// Shows what the server sent. It never shows locations, and it repeats the server's note that this is evidence, not the official record.
import { useT } from "@/hooks/useI18n";
import { formatClock, formatSeconds, insideSeconds } from "@/lib/smartGeoDay";
import type { SmartGeoDay } from "@/types/smartGeo";

interface SmartGeoDayViewProps {
  day: SmartGeoDay | null;
  isLoading: boolean;
  hasError: boolean;
}

function Tile({ label, value }: { label: string; value: string | number }) {
  return (
    <div style={{ padding: "10px 12px", border: "1px solid var(--outline-v)", borderRadius: 12, minWidth: 110 }}>
      <div style={{ fontSize: 12, color: "var(--on-variant)" }}>{label}</div>
      <div style={{ fontSize: 20, fontWeight: 700 }}>{value}</div>
    </div>
  );
}

export default function SmartGeoDayView({ day, isLoading, hasError }: SmartGeoDayViewProps) {
  const t = useT();
  if (isLoading) return <p role="status" style={{ color: "var(--on-variant)" }}>{t("Loading…")}</p>;
  if (hasError || day === null) return <p role="alert" style={{ color: "var(--error)" }}>{t("Could not load this day.")}</p>;
  if (!day.hasData) return <p role="status" style={{ color: "var(--on-variant)" }}>{t("Nothing was recorded for this day. That is not an absence.")}</p>;

  return (
    <div>
      <div className="alert alert-info" role="note" style={{ marginBottom: 12 }}><i className="ti ti-info-circle" /><span>{day.officialAttendanceNotice}</span></div>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 10, marginBottom: 14 }}>
        <Tile label={t("First in")} value={formatClock(day.firstInAt)} />
        <Tile label={t("Last out")} value={formatClock(day.lastOutAt)} />
        <Tile label={t("Times in")} value={day.timesIn} />
        <Tile label={t("Times out")} value={day.timesOut} />
        <Tile label={t("Time inside")} value={formatSeconds(insideSeconds(day))} />
        <Tile label={t("Time outside")} value={formatSeconds(day.totals.outsideSeconds)} />
      </div>
      {day.reviewRequired && <p role="status" style={{ fontSize: 13, color: "var(--error)" }}>{t("This day needs a review.")}</p>}
      <table className="sg-table" style={{ width: "100%" }}>
        <thead>
          <tr><th>{t("Where")}</th><th>{t("From")}</th><th>{t("To")}</th><th>{t("Length")}</th></tr>
        </thead>
        <tbody>
          {day.periods.map(period => (
            <tr key={`${period.kind}-${period.startAt}`}>
              <td>{period.kind === "INSIDE" ? t("Inside") : t("Outside")}</td>
              <td>{formatClock(period.startAt)}</td>
              <td>{period.isOpen ? t("Now") : formatClock(period.endAt)}</td>
              <td>{formatSeconds(period.seconds)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
