"use client";

// The ESS hero — greeting, role · id · org unit, today's date + shift, and the
// single white Punch in / Punch out button (reference: .ess-hero). Reuses the
// same employee profile fetch (employees/me) and the existing ClockInButton /
// useAttendanceStatus flow, so punching here is the exact same punch (with
// geofence + face verification) as every other punch button in the app.
//
// Restored to this exact shape (not the earlier gradient/Avatar rewrite) per
// a direct reference screenshot of the Attendance tab showing precisely this
// layout — photo + greeting/subtitle on the left, date/shift + a single plain
// "Punch in" button on the right, no extra correction-request link.

import { useEffect, useRef, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import ClockInButton from "@/components/ClockInButton";
import { useToast } from "@/components/ToastProvider";
import HomeDayComplete from "./HomeDayComplete";
import { formatWorked, isDayComplete } from "./dayComplete";
import { PROFILE_PHOTO_UPDATED_EVENT } from "@/hooks/useProfilePhotoUpload";
import type { AttendanceStatus } from "@/types/employeeDashboard";
import { getActiveLanguage, tr } from "@/lib/i18n/tr";
import { LANGUAGE_LOCALES } from "@/lib/i18n/languages";
import { formatDate } from "@/lib/formatDate";

interface Shift { name: string; start_time: string; end_time: string }

interface HomeProfile {
  full_name:         string;
  employee_id:       string;
  department:        string;
  designation:       string;
  org_unit_name?:    string | null;
  position_title?:   string | null;
  branch:            string;
  profile_photo_url: string | null;
}

function greetingWord(hour: number): string {
  if (hour < 12) return tr("Good morning");
  if (hour < 17) return tr("Good afternoon");
  return tr("Good evening");
}

function initials(name: string): string {
  return name.split(" ").filter(Boolean).map(n => n[0]).join("").toUpperCase().slice(0, 2);
}

interface Props {
  status: AttendanceStatus | null;
  onPunchSuccess: () => void;
  /** Someone else is looking at this workspace: no Punch in / out. */
  isReadOnly?: boolean;
  /** Excluded from Time Management: no shift and no Punch in / out. */
  isTimeExcluded?: boolean;
}

export default function HomeBanner({ status, onPunchSuccess, isReadOnly = false, isTimeExcluded = false }: Props) {
  const { data: profile, refetch: refetchProfile } = useFetch<HomeProfile>(API.employees.me);
  const { data: shift } = useFetch<Shift | null>(API.attendance.myShift);
  const { showToast } = useToast();
  const isComplete = isDayComplete(status);

  // The moment the employee punches out (they were in, now they are not), say so once.
  const wasClockedIn = useRef<boolean | null>(null);
  const [isCelebrating, setIsCelebrating] = useState(false);
  useEffect(() => {
    const isIn = status?.clocked_in ?? null;
    if (wasClockedIn.current === true && isIn === false && isDayComplete(status)) {
      showToast(tr("Today completed · {time} worked", { time: formatWorked(status?.working_hours) }), "success");
      setIsCelebrating(true);
    }
    if (isIn !== null) wasClockedIn.current = isIn;
  }, [status, showToast]);

  useEffect(() => {
    function onPhotoUpdated() { refetchProfile(); }
    window.addEventListener(PROFILE_PHOTO_UPDATED_EVENT, onPhotoUpdated);
    return () => window.removeEventListener(PROFILE_PHOTO_UPDATED_EVENT, onPhotoUpdated);
  }, [refetchProfile]);

  // The greeting and date depend on the viewer's clock and timezone. Rendering them on the server (whose timezone
  // differs from the browser's) makes the first client render disagree with the server HTML — React error #418 —
  // so they are filled in only after mount.
  const [now, setNow] = useState<Date | null>(null);
  useEffect(() => { setNow(new Date()); }, []);
  const greeting = now ? greetingWord(now.getHours()) : tr("Welcome");
  const firstName = (profile?.full_name ?? "").split(" ")[0];
  const subtitle = [
    profile?.position_title || profile?.designation,
    profile?.employee_id,
    profile?.org_unit_name || profile?.department,
  ].filter(Boolean).join(" · ");

  // shift is {} (not null) from the backend when no default shift is
  // configured — check for a real field, not just object truthiness.
  const shiftLabel = shift?.start_time
    ? `${shift.name} · ${shift.start_time}–${shift.end_time}`
    : status?.clocked_in
      ? tr("Punched in · {time}", { time: status.clock_in_time ?? "—" })
      : tr("Not punched in yet");

  return (
    <section className="ess-hero">
      <div className="ess-person">
        <div
          className="ess-photo"
          aria-hidden="true"
          style={{
            backgroundImage: profile?.profile_photo_url ? `url(${profile.profile_photo_url})` : "none",
            backgroundSize: "cover", backgroundPosition: "center", backgroundColor: "rgba(255,255,255,.18)",
            display: "grid", placeItems: "center", color: "#fff", fontWeight: 800, fontSize: 20,
          }}
        >
          {!profile?.profile_photo_url && profile ? initials(profile.full_name) : null}
        </div>
        <div>
          <h1>{firstName ? tr("{greeting}, {name}", { greeting, name: firstName }) : greeting}</h1>
          <p>{subtitle || tr("Welcome to your workspace")}</p>
        </div>
      </div>
      <div className="ess-clock">
        <div>
          <b>{now ? `${now.toLocaleDateString(LANGUAGE_LOCALES[getActiveLanguage()], { weekday: "long" })}, ${formatDate(now)}` : " "}</b>
          {!isTimeExcluded && <span>{shiftLabel}</span>}
        </div>
        {isComplete && status ? (
          <HomeDayComplete
            summary={`${status.clock_in_time} → ${status.clock_out_time} · ${formatWorked(status.working_hours)}`}
            celebrate={isCelebrating}
          />
        ) : (
          !isReadOnly && !isTimeExcluded && <ClockInButton variant="ess" onPunchSuccess={onPunchSuccess} />
        )}
      </div>
    </section>
  );
}
