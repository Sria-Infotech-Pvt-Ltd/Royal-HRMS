"use client";

// The employee's own Smart Geo history on My Attendance: one row per day of the month (first in, last out, how many times they
// had a break, time outside, net working time). Opening a day lists every arrival and departure. It appears only when Smart Geo is on for them.
import { Fragment, useState } from "react";
import { useT } from "@/hooks/useI18n";
import { useMySmartGeoHistoryMonth } from "@/hooks/useSmartGeoHistory";
import { formatClock } from "@/lib/smartGeoDay";
import { formatDayHeading, formatMinutes, formatMonthTitle, isCurrentOrFutureMonth, shiftMonth } from "@/lib/smartGeoHistory";
import "./smartGeoHistory.css";
import SmartGeoHistoryDayDetail from "./SmartGeoHistoryDayDetail";
import SmartGeoStatusPill from "./SmartGeoStatusPill";

const COLUMN_COUNT = 9;

function Tile({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="sgh-tile">
      <div className="sgh-tile-label">{label}</div>
      <div className="sgh-tile-value">{value}</div>
    </div>
  );
}

export default function SmartGeoHistoryCard() {
  const t = useT();
  const now = new Date();
  const [view, setView] = useState({ year: now.getFullYear(), month: now.getMonth() + 1 });
  // undefined = nothing chosen yet, so the newest day is shown open (like the phone); null = the person closed it.
  const [openChoice, setOpenChoice] = useState<string | null | undefined>(undefined);
  const { isEnabled, month, loading, error, refetch } = useMySmartGeoHistoryMonth(view.year, view.month);
  if (!isEnabled) return null;

  const move = (delta: number) => { setOpenChoice(undefined); setView(shiftMonth(view.year, view.month, delta)); };
  const days = month?.days ?? [];
  const openDate = openChoice === undefined ? (days.length > 0 ? days[days.length - 1].date : null) : openChoice;
  const totalBreaks = days.reduce((sum, day) => sum + day.breakCount, 0);
  const totalArrivals = days.reduce((sum, day) => sum + day.arrivalCount, 0);
  const totalDepartures = days.reduce((sum, day) => sum + day.departureCount, 0);

  return (
    <div className="card" style={{ marginTop: 16 }}>
      <div className="card-header"><div className="card-title"><i className="ti ti-map-pin" /> {t("My Smart Geo history")}</div></div>
      <div className="card-body">
        <div className="sgh-nav">
          <button className="btn btn-ghost btn-sm" onClick={() => move(-1)} aria-label={t("Previous month")} title={t("Previous month")}><i className="ti ti-chevron-left" /></button>
          <strong className="sgh-nav-title">{formatMonthTitle(view.year, view.month)}</strong>
          <button className="btn btn-ghost btn-sm" onClick={() => move(1)} disabled={isCurrentOrFutureMonth(view.year, view.month)} aria-label={t("Next month")} title={t("Next month")}><i className="ti ti-chevron-right" /></button>
        </div>
        {loading && <p role="status" style={{ color: "var(--on-variant)" }}>{t("Loading…")}</p>}
        {!loading && (error || month === null) && (
          <p role="alert" style={{ color: "var(--error)" }}>{t("Could not load this month.")} <button className="btn btn-ghost btn-sm" onClick={refetch}>{t("Retry")}</button></p>
        )}
        {!loading && month !== null && days.length === 0 && <p role="status" style={{ color: "var(--on-variant)" }}>{t("Nothing was recorded for this month. That is not an absence.")}</p>}
        {!loading && month !== null && days.length > 0 && (
          <>
            <div className="sgh-tiles">
              <Tile label={t("Days recorded")} value={month.totals.daysWithData} />
              <Tile label={t("Arrivals")} value={totalArrivals} />
              <Tile label={t("Departures")} value={totalDepartures} />
              <Tile label={t("Breaks")} value={totalBreaks} />
              <Tile label={t("Time outside")} value={formatMinutes(month.totals.totalBreakMinutes)} />
              <Tile label={t("Net working")} value={formatMinutes(month.totals.totalNetWorkingMinutes)} />
            </div>
            <p className="sgh-muted" style={{ margin: "0 0 10px" }}>{t("Breaks are included in your working hours.")}</p>
            <div className="table-wrap" style={{ overflowX: "auto" }}>
              <table className="sgh-table">
                <thead>
                  <tr>
                    <th>{t("Date")}</th><th>{t("First in")}</th><th>{t("Last out")}</th><th>{t("Arrivals")}</th><th>{t("Departures")}</th><th>{t("Breaks")}</th>
                    <th>{t("Time outside")}</th><th>{t("Net working")}</th><th>{t("Status")}</th>
                  </tr>
                </thead>
                <tbody>
                  {[...days].reverse().map(day => (
                    <Fragment key={day.date}>
                      <tr className="sgh-row" onClick={() => setOpenChoice(openDate === day.date ? null : day.date)}>
                        <td data-cell="date"><button className="btn btn-ghost btn-sm" aria-expanded={openDate === day.date} aria-label={`${t("Details")} ${formatDayHeading(day.date)}`}>{formatDayHeading(day.date)}</button></td>
                        <td data-label={t("First in")}>{formatClock(day.firstCheckIn)}</td>
                        <td data-label={t("Last out")}>{day.lastCheckOut ? formatClock(day.lastCheckOut) : "—"}</td>
                        <td data-label={t("Arrivals")}>{day.arrivalCount}</td>
                        <td data-label={t("Departures")}>{day.departureCount}</td>
                        <td data-label={t("Breaks")}>{day.breakCount}</td>
                        <td data-label={t("Time outside")}>{formatMinutes(day.totalBreakMinutes)}</td>
                        <td data-label={t("Net working")}>{formatMinutes(day.netWorkingMinutes)}</td>
                        <td data-cell="status"><SmartGeoStatusPill status={day.status} /></td>
                      </tr>
                      {openDate === day.date && (
                        <tr className="sgh-detail-row"><td colSpan={COLUMN_COUNT} className="sgh-detail"><SmartGeoHistoryDayDetail date={day.date} /></td></tr>
                      )}
                    </Fragment>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
