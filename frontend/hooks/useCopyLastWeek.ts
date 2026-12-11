"use client";

import { useEffect, useRef, useState } from "react";
import { tr } from "@/lib/i18n/tr";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import { addDays } from "@/lib/timesheet";
import type { TimesheetWeekView } from "@/types/timesheet";

/**
 * "Copy last week": reads the previous week's sheet only when asked, hands it to `apply` once, then lets go of it.
 * `apply` returns how many cells it filled (or null to say nothing); the hook turns that into a short message.
 */
export function useCopyLastWeek(week: string, apply: (previous: TimesheetWeekView) => number) {
  const [isWanted, setIsWanted] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const previousWeek = addDays(week, -7);
  const { data, error } = useFetch<TimesheetWeekView>(isWanted ? API.attendance.timesheets.myWeekView(previousWeek) : null);
  const applyRef = useRef(apply);
  useEffect(() => { applyRef.current = apply; });

  useEffect(() => {
    if (!isWanted) return;
    if (error) { setMessage(tr("Last week could not be loaded.")); setIsWanted(false); return; }
    if (data && data.week_start === previousWeek) {
      const filled = applyRef.current(data);
      setMessage(filled > 0 ? tr("Copied {count} entries from last week.", { count: filled }) : tr("Nothing to copy: last week has no hours for these projects, or this week's days are already filled."));
      setIsWanted(false);
    }
  }, [isWanted, data, error, previousWeek]);

  return { isCopying: isWanted, message, copyLastWeek: () => { setMessage(null); setIsWanted(true); }, clearMessage: () => setMessage(null) };
}
