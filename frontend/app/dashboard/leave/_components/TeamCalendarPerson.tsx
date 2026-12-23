"use client";

import type { CSSProperties } from "react";
import { LEAVE_TYPE_CONFIG, type LeaveTypeKey } from "../_data";
import { tr } from "@/lib/i18n/tr";
import HolderAvatar from "@/app/dashboard/org-chart/_components/HolderAvatar";
import { shortDate, type CalEvent } from "./teamCalendarModel";

export function accentOf(type: LeaveTypeKey): CSSProperties {
  return { "--tc-accent": LEAVE_TYPE_CONFIG[type]?.color ?? "var(--primary)" } as CSSProperties;
}

function rangeText(event: CalEvent): string {
  return event.start_date === event.end_date ? shortDate(event.start_date) : `${shortDate(event.start_date)} - ${shortDate(event.end_date)}`;
}

/** One leave: who, what kind, which dates, how many days. A button when a click does something (picks that day). */
export default function TeamCalendarPerson({ event, onClick }: { event: CalEvent; onClick?: () => void }) {
  const body = (
    <>
      <HolderAvatar name={event.employee_name} photoUrl={event.profile_photo_url} className="tc-ava" />
      <span className="tc-pmain">
        <span className="tc-pname">{event.employee_name}</span>
        <span className="tc-pmeta">{event.leave_type_display} · {rangeText(event)}</span>
      </span>
      <span className="tc-pdays">{tr(event.total_days === 1 ? "{count} day" : "{count} days", { count: event.total_days })}</span>
    </>
  );
  return onClick
    ? <button type="button" className="tc-person is-click" style={accentOf(event.leave_type)} onClick={onClick}>{body}</button>
    : <div className="tc-person" style={accentOf(event.leave_type)}>{body}</div>;
}
