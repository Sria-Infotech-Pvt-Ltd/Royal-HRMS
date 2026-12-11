"use client";

import { tr } from "@/lib/i18n/tr";
import TeamCalendarPerson from "./TeamCalendarPerson";
import type { CalEvent } from "./teamCalendarModel";

/** Every leave this month, under the grid. Picking one jumps the details panel to the day it starts (or the 1st, if it began earlier). */
export default function TeamCalendarMonthList({ events, monthStartIso, onSelect }: { events: CalEvent[]; monthStartIso: string; onSelect: (iso: string) => void }) {
  if (events.length === 0) return null;
  return (
    <section className="tc-month">
      <div className="tc-sec" style={{ marginBottom: 10 }}><span>{tr("Leaves this month")}</span><span className="tc-count">{events.length}</span></div>
      <div className="tc-people is-cols">
        {events.map(event => (
          <TeamCalendarPerson key={event.id} event={event} onClick={() => onSelect(event.start_date > monthStartIso ? event.start_date : monthStartIso)} />
        ))}
      </div>
    </section>
  );
}
