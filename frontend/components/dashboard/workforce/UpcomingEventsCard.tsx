"use client";

// The next few dated events: company holidays, this month's work anniversaries and the payroll pay date. Built from the holiday
// calendar, the HR lifecycle widget and the payroll overview; anything the viewer may not see is simply left out.

import Link from "next/link";
import { useState } from "react";
import { useAfterMount } from "@/hooks/useAfterMount";
import { useBirthdayWish } from "@/hooks/useBirthdayWish";
import { useT } from "@/hooks/useI18n";
import type { WorkforceDashboardData } from "@/hooks/useWorkforceDashboard";
import { localIsoDate, upcomingEvents, type BirthdayWishTarget } from "@/lib/workforceDashboard";
import { WfIcon } from "@/components/dashboard/WorkforceWidgets";
import BirthdayWishModal from "./BirthdayWishModal";
import WidgetState from "./WidgetState";

// Module-level so useAfterMount gets a stable function.
const todayIso = () => localIsoDate(new Date());

function dayParts(iso: string): { month: string; day: string } {
  const [year, month, day] = iso.slice(0, 10).split("-").map(Number);
  const date = new Date(year, month - 1, day);
  return { month: date.toLocaleDateString("en-IN", { month: "short" }), day: String(day).padStart(2, "0") };
}

export default function UpcomingEventsCard({ data }: { data: WorkforceDashboardData }) {
  const t = useT();
  const today = useAfterMount(todayIso, "");   // the viewer's own day, read after mount
  const { holidays, lifecycle, payroll, birthdays } = data;
  const wishes = useBirthdayWish();
  const [wishing, setWishing] = useState<BirthdayWishTarget | null>(null);
  const events = today ? upcomingEvents({
    today,
    holidays: holidays.data?.holidays ?? [],
    anniversaries: lifecycle.data?.upcoming_anniversaries?.employees ?? [],
    payroll: payroll.data,
    birthdays: birthdays.data ?? [],
  }) : [];

  return (
    <section className="wf-card wfx-card" aria-labelledby="wfx-events-title">
      <header className="wfx-card-head">
        <span className="wfx-head-ico">{WfIcon.calendar}</span>
        <div>
          <h2 id="wfx-events-title">{t("Upcoming events")}</h2>
          <p>{t("Holidays, birthdays, anniversaries and pay day")}</p>
        </div>
        <Link href="/dashboard/leave?tab=calendar" className="wf-link">{t("View calendar")}</Link>
      </header>
      <WidgetState
        loading={!today || holidays.loading || lifecycle.loading} status={null} error={null}
        isEmpty={events.length === 0} emptyText={t("Nothing scheduled in the coming weeks.")} onRetry={holidays.refetch}
      >
        <ul className="wfx-events">
          {events.map(event => {
            const { month, day } = dayParts(event.date);
            const body = (
              <>
                <span className="wfx-date"><small>{month}</small><b>{day}</b></span>
                <span className="wfx-event-text"><b>{event.title}</b><small>{event.detail}</small></span>
                <span className={`wfx-tag ${event.tone}`}>{event.tag}</span>
              </>
            );
            const wish = event.wish;
            // A birthday inside the wish window opens the message box; once wished, it is plain text with a "Sent" tag.
            if (wish && wishes.hasSent(wish.employeeId, event.date)) {
              return (
                <li key={event.key}>
                  <div className="wfx-event-row">
                    <span className="wfx-date"><small>{month}</small><b>{day}</b></span>
                    <span className="wfx-event-text"><b>{event.title}</b><small>{event.detail}</small></span>
                    <span className="wfx-tag ok"><i className="ti ti-check" aria-hidden="true" /> {t("Sent")}</span>
                  </div>
                </li>
              );
            }
            return (
              <li key={event.key}>
                {wish
                  ? <button type="button" className="wfx-event-row" onClick={() => setWishing(wish)}>{body}</button>
                  : event.href ? <Link href={event.href}>{body}</Link> : <div className="wfx-event-row">{body}</div>}
              </li>
            );
          })}
        </ul>
      </WidgetState>
      {wishing && (
        <BirthdayWishModal
          target={wishing} isSending={wishes.isSending} onClose={() => setWishing(null)}
          onSend={async message => { if (await wishes.send(wishing.employeeId, message)) setWishing(null); }}
        />
      )}
    </section>
  );
}
