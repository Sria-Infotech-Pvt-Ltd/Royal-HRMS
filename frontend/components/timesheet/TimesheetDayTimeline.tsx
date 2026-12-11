"use client";

// One day from clock-in to clock-out: a bar of working time with the company's lunch / break shown as its own segment, and the
// numbers behind it. The break is the company rule (attendance deducts it from every finished day), not a punched interval.

import { useT } from "@/hooks/useI18n";
import { formatHours } from "@/lib/timesheet";
import type { TimesheetDay } from "@/types/timesheet";

function minutesOf(clock: string): number {
  const [hours, minutes] = clock.split(":").map(Number);
  return hours * 60 + minutes;
}

function duration(minutes: number): string {
  return `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, "0")}m`;
}

interface Props { day: TimesheetDay }

export default function TimesheetDayTimeline({ day }: Props) {
  const t = useT();
  if (!day.first_in) return <p className="ts-muted">{t("No punches on this day.")}</p>;
  const nowMinutes = new Date().getHours() * 60 + new Date().getMinutes();
  const end = day.last_out ? minutesOf(day.last_out) : nowMinutes;
  const gross = Math.max(0, end - minutesOf(day.first_in));
  const lunch = Math.min(day.break_minutes, gross);
  const before = Math.round((gross - lunch) / 2);
  const share = (minutes: number) => `${gross > 0 ? (minutes / gross) * 100 : 0}%`;
  return (
    <div className="ts-timeline" aria-label={t("Clock in to clock out")}>
      <div className="ts-tl-bar" aria-hidden="true">
        <i className="ts-tl-work" style={{ width: share(before) }} />
        {lunch > 0 && <i className="ts-tl-lunch" style={{ width: share(lunch) }} />}
        <i className={`ts-tl-work${day.is_clocked_in ? " live" : ""}`} style={{ width: share(gross - lunch - before) }} />
      </div>
      <div className="ts-tl-legend">
        <span><b>{t("Clock in")}</b> {day.first_in}</span>
        {lunch > 0 && <span className="lunch"><b>{t("Lunch / break")}</b> {t("{minutes} min deducted", { minutes: lunch })}</span>}
        <span><b>{t("Clock out")}</b> {day.last_out || t("Still working")}</span>
        <span><b>{t("Net worked")}</b> {duration(day.attendance_minutes)} ({formatHours(day.attendance_minutes / 60)} h)</span>
      </div>
    </div>
  );
}
