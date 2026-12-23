"use client";

// The picked day's holidays and birthdays, under the people who are away. A birthday that is close can be wished from here.

import { useState } from "react";
import BirthdayWishModal from "@/components/dashboard/workforce/BirthdayWishModal";
import HolderAvatar from "@/app/dashboard/org-chart/_components/HolderAvatar";
import { useBirthdayWish } from "@/hooks/useBirthdayWish";
import type { CalendarBirthday, CalendarHoliday } from "@/hooks/useCalendarExtras";
import { tr } from "@/lib/i18n/tr";
import type { BirthdayWishTarget } from "@/lib/workforceDashboard";

const WISH_DAYS_BEFORE = 7;   // matches DAYS_BEFORE / DAYS_AFTER in backend apps/notifications/views_birthday_wish.py
const WISH_DAYS_AFTER = 3;

function daysFromToday(iso: string, todayIso: string): number {
  return Math.round((new Date(`${iso}T12:00:00`).getTime() - new Date(`${todayIso}T12:00:00`).getTime()) / 86_400_000);
}

interface Props { selectedIso: string; todayIso: string; holidays: CalendarHoliday[]; birthdays: CalendarBirthday[] }

export default function TeamCalendarDayExtras({ selectedIso, todayIso, holidays, birthdays }: Props) {
  const wishes = useBirthdayWish();
  const [wishing, setWishing] = useState<BirthdayWishTarget | null>(null);
  const dayHolidays = holidays.filter(holiday => holiday.date === selectedIso);
  const dayBirthdays = birthdays.filter(person => person.date === selectedIso);
  const offset = daysFromToday(selectedIso, todayIso);
  const isWishable = offset >= -WISH_DAYS_AFTER && offset <= WISH_DAYS_BEFORE;
  if (dayHolidays.length === 0 && dayBirthdays.length === 0) return null;

  return (
    <div className="tc-extras">
      {dayHolidays.map(holiday => (
        <div key={holiday.id} className="tc-person" style={{ "--tc-accent": "var(--success, #16a34a)" } as React.CSSProperties}>
          <span className="tc-ava"><i className="ti ti-flag" aria-hidden="true" /></span>
          <span className="tc-pmain">
            <span className="tc-pname">{holiday.name}</span>
            <span className="tc-pmeta">{holiday.is_optional ? tr("Optional holiday") : tr("Company holiday")}</span>
          </span>
          <span className="tc-pdays">{tr("Holiday")}</span>
        </div>
      ))}
      {dayBirthdays.map(person => (
        <div key={person.employee_id} className="tc-person" style={{ "--tc-accent": "var(--warn, #f59e0b)" } as React.CSSProperties}>
          <HolderAvatar name={person.full_name} photoUrl={person.profile_photo_url} className="tc-ava" />
          <span className="tc-pmain">
            <span className="tc-pname">{tr("{name}'s birthday", { name: person.full_name })}</span>
            <span className="tc-pmeta">{tr("Birthday")}</span>
          </span>
          {isWishable && (wishes.hasSent(person.employee_id, person.date)
            ? <span className="badge badge-success"><i className="ti ti-check" aria-hidden="true" /> {tr("Sent")}</span>
            : <button type="button" className="btn btn-ghost btn-sm" onClick={() => setWishing({ employeeId: person.employee_id, name: person.full_name })}>
                <i className="ti ti-confetti" aria-hidden="true" /> {tr("Send your wishes")}
              </button>)}
        </div>
      ))}
      {wishing && (
        <BirthdayWishModal
          target={wishing} isSending={wishes.isSending} onClose={() => setWishing(null)}
          onSend={async message => { if (await wishes.send(wishing.employeeId, message)) setWishing(null); }}
        />
      )}
    </div>
  );
}
