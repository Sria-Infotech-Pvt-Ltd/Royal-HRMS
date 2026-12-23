"use client";

import { useState } from "react";
import { usePunchFlow } from "@/hooks/usePunchFlow";
import { useTodayAttendanceMode } from "@/hooks/useTodayAttendanceMode";
import CorrectionModal from "@/app/dashboard/my-attendance/_components/CorrectionModal";
import FaceVerificationModal from "@/components/FaceVerificationModal";
import { formatLockoutCountdown } from "@/lib/faceApi/lockout";
import { tr } from "@/lib/i18n/tr";
import { useMyAttendanceRequirements } from "@/hooks/useMyAttendanceRequirements";
import PunchBlockedNote from "@/components/attendance/PunchBlockedNote";

function todayString() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

interface Props {
  /** Called after a punch in/out request succeeds — lets the parent refresh
   *  any sibling widgets (KPIs, attendance status) that read the same data. */
  onPunchSuccess?: () => void;
  /** "ess" renders the Employee Self Service hero's single white "Punch in / Punch out" button
   *  (same punch + geofence + face-verification flow underneath). */
  variant?: "default" | "ess";
}

export default function ClockInButton({ onPunchSuccess, variant = "default" }: Props) {
  // "wfh" on an approved work-from-home day, so this button checks the WFH location like the My Attendance clock does.
  const MODE = useTodayAttendanceMode();
  // The whole punch sequence (face gate, camera at once with the geofence check alongside, stale-attempt guards)
  // lives in usePunchFlow, shared with the My Attendance ClockWidget.
  const {
    session, isPunching, isClockedIn, isBusy, isLockedOut, lockoutSecondsRemaining, handlePunch, faceModal,
  } = usePunchFlow({ mode: MODE, onPunchSuccess });
  const [showModal, setShowModal] = useState(false);
  // HR can pause attendance until the employee finishes something (profile photo, ...): the button is off and says why.
  // Only clock-IN is ever paused: someone who is already clocked in can always clock out.
  const { isBlocked, blockingLabels } = useMyAttendanceRequirements();
  const isRequirementBlocked = isBlocked && !isClockedIn;
  const isOff = isBusy || isRequirementBlocked;
  const blockedTitle = isRequirementBlocked ? tr("Clock-in is paused until you finish: {items}", { items: blockingLabels.join(", ") }) : undefined;

  // One punch in and one punch out a day: once both are used, there is nothing left to press.
  const isDayComplete = session?.is_day_complete ?? false;
  // After too many failed face attempts the button stays disabled and counts down ("Please wait mm:ss").
  const waitLabel   = tr("Please wait {time}", { time: formatLockoutCountdown(lockoutSecondsRemaining) });

  if (variant === "ess" && isDayComplete) return null;

  if (variant === "ess") {
    return (
      <>
        <button type="button" className="btn" onClick={() => void handlePunch()} disabled={isOff} title={blockedTitle} aria-pressed={isClockedIn} suppressHydrationWarning>
          {isLockedOut ? waitLabel : isPunching ? tr("Please wait…") : isClockedIn ? tr("Punch out") : tr("Punch in")}
        </button>
        <FaceVerificationModal {...faceModal} />
      </>
    );
  }

  return (
    <>
      <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 10 }}>
        {isRequirementBlocked && !isDayComplete && <PunchBlockedNote labels={blockingLabels} isOnDark />}
        {isDayComplete ? (
          <div
            role="status"
            style={{
              display: "inline-flex", alignItems: "center", gap: 7, padding: "7px 16px", borderRadius: 6,
              border: "1.5px solid rgba(74,222,128,0.45)", background: "rgba(22,163,74,0.18)", color: "#fff",
              fontSize: 13, fontWeight: 700, whiteSpace: "nowrap",
            }}
          >
            <i className="ti ti-circle-check" style={{ fontSize: 15 }} />
            {tr("Day Complete")}
          </div>
        ) : (
        <button
          onClick={() => void handlePunch()}
          disabled={isOff}
          style={{
            display: "inline-flex", alignItems: "center", gap: 7,
            padding: "7px 16px", borderRadius: 6,
            border: `1.5px solid ${isClockedIn ? "rgba(248,113,113,0.45)" : "rgba(74,222,128,0.45)"}`,
            cursor: isOff ? "not-allowed" : "pointer",
            fontSize: 13, fontWeight: 700,
            background: isClockedIn ? "rgba(220,38,38,0.18)" : "rgba(22,163,74,0.18)",
            color: "#fff",
            opacity: isOff ? 0.6 : 1,
            boxShadow: "0 2px 12px rgba(0,0,0,0.25)",
            transition: "background 0.15s, border-color 0.15s, transform 0.1s, opacity 0.15s",
            letterSpacing: "0.01em", whiteSpace: "nowrap",
          }}
          onMouseEnter={e => { if (!isBusy) (e.currentTarget as HTMLButtonElement).style.transform = "translateY(-1px)"; }}
          onMouseLeave={e => { (e.currentTarget as HTMLButtonElement).style.transform = "translateY(0)"; }}
        >
          {isLockedOut ? (
            <>
              <i className="ti ti-lock" style={{ fontSize: 14 }} />
              {waitLabel}
            </>
          ) : isPunching ? (
            <>
              <i className="ti ti-loader-2" style={{ fontSize: 14, animation: "spin 1s linear infinite" }} />
              {tr("Please wait…")}
            </>
          ) : (
            <>
              <span style={{
                width: 7, height: 7, borderRadius: "50%", flexShrink: 0,
                background: isClockedIn ? "#f87171" : "#4ade80",
                animation: !isClockedIn ? "clockPulse 2s ease-in-out infinite" : "none",
              }} />
              <i className={`ti ${isClockedIn ? "ti-clock-out" : "ti-clock-in"}`} style={{ fontSize: 14 }} />
              {isClockedIn ? tr("Punch Out") : tr("Punch In")}
            </>
          )}
        </button>
        )}

        <button
          onClick={() => setShowModal(true)}
          style={{
            display: "inline-flex", alignItems: "center", gap: 5,
            padding: 0, border: "none", background: "transparent",
            cursor: "pointer", fontSize: 11, fontWeight: 500,
            color: "rgba(255,255,255,0.65)",
            textDecoration: "underline", textDecorationColor: "rgba(255,255,255,0.3)",
            textUnderlineOffset: "2px", transition: "color 0.15s",
          }}
          onMouseEnter={e => { (e.currentTarget as HTMLButtonElement).style.color = "rgba(255,255,255,0.95)"; }}
          onMouseLeave={e => { (e.currentTarget as HTMLButtonElement).style.color = "rgba(255,255,255,0.65)"; }}
        >
          <i className="ti ti-flag-3" style={{ fontSize: 11 }} />
          {tr("Request Attendance Correction")}
        </button>
      </div>

      <CorrectionModal
        isOpen={showModal}
        date={todayString()}
        onClose={() => setShowModal(false)}
        onSuccess={() => setShowModal(false)}
      />

      <FaceVerificationModal {...faceModal} />
    </>
  );
}
