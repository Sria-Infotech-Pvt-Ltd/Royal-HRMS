"use client";

// What the Team calendar shows besides leave: the month's company holidays and everyone's birthdays.

import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";

export interface CalendarHoliday { id: string; name: string; date: string; is_optional?: boolean }
export interface CalendarBirthday { employee_id: string; full_name: string; profile_photo_url?: string | null; date: string }

interface HolidaysResponse { holidays: CalendarHoliday[] }

export function useCalendarExtras(year: number, month: number) {
  const holidays = useFetch<HolidaysResponse>(`${API.leave.holidays}?year=${year}`);
  const birthdays = useFetch<CalendarBirthday[]>(`${API.leave.calendarBirthdays}?year=${year}&month=${month + 1}`);
  const monthPrefix = `${year}-${String(month + 1).padStart(2, "0")}`;
  return {
    holidays: (holidays.data?.holidays ?? []).filter(holiday => holiday.date.startsWith(monthPrefix)),
    birthdays: birthdays.data ?? [],
  };
}
