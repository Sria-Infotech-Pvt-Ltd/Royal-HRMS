"use client";

// One day of the Smart Geo history: every arrival and departure in order, and each break. Only what the server sent; never a location.
import { useT } from "@/hooks/useI18n";
import { useMySmartGeoHistoryDay } from "@/hooks/useSmartGeoHistory";
import { formatClock } from "@/lib/smartGeoDay";
import { buildDayBar, formatMinutes } from "@/lib/smartGeoHistory";
import SmartGeoDayBar from "./SmartGeoDayBar";
import SmartGeoStatusPill from "./SmartGeoStatusPill";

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
      <div className="sgh-tiles">
        <div className="sgh-tile">
          <div className="sgh-tile-label">{t("Net working")}</div>
          <div className="sgh-tile-value">{day.summary.status === "PENDING_VERIFICATION" ? t("Pending verification") : formatMinutes(day.summary.netWorkingMinutes)}</div>
        </div>
        <div className="sgh-tile"><div className="sgh-tile-label">{t("First in")}</div><div className="sgh-tile-value">{formatClock(day.summary.firstCheckIn)}</div></div>
        <div className="sgh-tile"><div className="sgh-tile-label">{t("Last out")}</div><div className="sgh-tile-value">{day.summary.lastCheckOut ? formatClock(day.summary.lastCheckOut) : "—"}</div></div>
        <div className="sgh-tile"><div className="sgh-tile-label">{t("Total office")}</div><div className="sgh-tile-value">{formatMinutes(day.summary.totalDurationMinutes)}</div></div>
        <div className="sgh-tile"><div className="sgh-tile-label">{t("Time outside")}</div><div className="sgh-tile-value">{formatMinutes(day.summary.totalBreakMinutes)}</div></div>
        <div className="sgh-tile"><div className="sgh-tile-label">{t("Status")}</div><div className="sgh-tile-value"><SmartGeoStatusPill status={day.summary.status} /></div></div>
      </div>
      {day.summary.reviewRequired && <div className="alert alert-warn" role="alert"><i className="ti ti-alert-circle" /><span>{t("This day needs verification. Official net working hours are not final.")}</span></div>}
      {day.summary.dailyVerificationMissing && <div className="alert alert-info" role="note"><i className="ti ti-info-circle" /><span>{t("Smart Geo daily face check not done. Your official attendance is not affected.")}</span></div>}
      {day.isProvisional && <div className="alert alert-info" role="note"><i className="ti ti-info-circle" /><span>{t("This day is not over yet: the totals will still change.")}</span></div>}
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
