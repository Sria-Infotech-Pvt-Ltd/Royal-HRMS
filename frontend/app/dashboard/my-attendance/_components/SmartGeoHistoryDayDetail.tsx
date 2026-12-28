"use client";

// One day of the Smart Geo history: every arrival and departure in order, and each break. Only what the server sent; never a location.
import { useT } from "@/hooks/useI18n";
import { useMySmartGeoHistoryDay } from "@/hooks/useSmartGeoHistory";
import { formatClock } from "@/lib/smartGeoDay";
import { buildDayBar, formatMinutes } from "@/lib/smartGeoHistory";
import SmartGeoDayBar from "./SmartGeoDayBar";

interface SmartGeoHistoryDayDetailProps {
  date: string;
}

export default function SmartGeoHistoryDayDetail({ date }: SmartGeoHistoryDayDetailProps) {
  const t = useT();
  const { day, loading, error, refetch } = useMySmartGeoHistoryDay(date);
  if (loading) return <p role="status" style={{ color: "var(--on-variant)" }}>{t("Loading…")}</p>;
  if (error || day === null) {
    return (
      <p role="alert" style={{ color: "var(--error)" }}>
        {t("Could not load this day.")} <button className="btn btn-ghost btn-sm" onClick={refetch}>{t("Retry")}</button>
      </p>
    );
  }

  const bar = buildDayBar(day);
  return (
    <div style={{ display: "grid", gap: 16 }}>
      {bar !== null && <SmartGeoDayBar bar={bar} />}
      <div>
        <div style={{ fontWeight: 600, marginBottom: 8 }}>{t("Every arrival and departure")}</div>
        <ul className="sgh-timeline">
          {day.events.map(event => (
            <li key={event.id} className="sgh-event" data-kind={event.eventType === "CHECK_IN" ? "in" : "out"}>
              <strong>{event.eventType === "CHECK_IN" ? t("Office arrival") : t("Office departure")}</strong>
              <span className="sgh-event-time">{formatClock(event.eventTimestamp)}</span>
              <span className="sgh-muted">{event.branch.name}</span>
              {event.eventStatus === "FLAGGED" && <span className="badge badge-warn" style={{ fontSize: 10 }}>{t("Flagged")}</span>}
              {!event.countsInCalculation && <span className="badge badge-neutral" style={{ fontSize: 10 }}>{t("Repeated, not counted")}</span>}
            </li>
          ))}
        </ul>
      </div>
      <div>
        <div style={{ fontWeight: 600, marginBottom: 6 }}>{t("Breaks")}</div>
        {day.breaks.length === 0 ? (
          <p style={{ margin: 0, color: "var(--on-variant)" }}>{t("No breaks recorded for this date.")}</p>
        ) : (
          <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: 6 }}>
            {day.breaks.map(item => (
              <li key={item.breakNumber}>
                {t("Break {number}", { number: item.breakNumber })}: {formatClock(item.breakStart)} – {item.breakEnd ? formatClock(item.breakEnd) : t("Now")}
                {" · "}{formatMinutes(item.durationMinutes)}
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="alert alert-info" role="note"><i className="ti ti-info-circle" /><span>{day.officialAttendanceNotice}</span></div>
    </div>
  );
}
