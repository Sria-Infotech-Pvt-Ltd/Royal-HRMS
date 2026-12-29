// The shapes of the Smart Geo history endpoints (backend/apps/auto_attendance/MOBILE_API_CONTRACT.md, section 8c). Times are ISO text with an offset.

export type SmartGeoHistoryStatus =
  | "NO_RECORDED_EVENTS" | "REJECTED" | "PENDING_VERIFICATION" | "INCOMPLETE" | "IN_PROGRESS" | "ON_BREAK" | "COMPLETED";

export interface SmartGeoHistoryMonthDay {
  date: string;
  firstCheckIn: string | null;
  lastCheckOut: string | null;
  totalDurationMinutes: number;
  totalBreakMinutes: number;
  totalBreakSeconds: number;
  netWorkingMinutes: number;
  netWorkingSeconds: number;
  presenceMinutes: number;
  breakCount: number;
  arrivalCount: number;
  departureCount: number;
  status: SmartGeoHistoryStatus;
  verificationStatus: "VERIFIED" | "UNVERIFIED";
  isProvisional: boolean;
  issues: string[];
  reviewReasons: string[];
  dailyVerificationMissing: boolean;
}

export interface SmartGeoHistoryMonth {
  year: number;
  month: number;
  timezone: string;
  days: SmartGeoHistoryMonthDay[];
  totals: {
    daysWithData: number;
    totalNetWorkingMinutes: number;
    totalBreakMinutes: number;
    totalNetWorkingSeconds: number;
    totalBreakSeconds: number;
  };
}

export interface SmartGeoHistoryEvent {
  id: string;
  eventType: "CHECK_IN" | "CHECK_OUT";
  eventTimestamp: string;
  eventSource: string;
  eventStatus: "ACCEPTED" | "FLAGGED" | "REJECTED";
  verificationStatus: "VERIFIED" | "UNVERIFIED";
  branch: { id: string; name: string };
  receivedAt: string;
  countsInCalculation: boolean;
}

export interface SmartGeoHistoryBreak {
  breakNumber: number;
  breakStart: string;
  breakEnd: string | null;
  durationMinutes: number;
  durationSeconds: number;
  status: "COMPLETED" | "ONGOING";
}

export interface SmartGeoHistoryDay {
  date: string;
  hasData: boolean;
  isProvisional: boolean;
  summary: {
    firstCheckIn: string | null;
    lastCheckOut: string | null;
    totalDurationMinutes: number;
    totalBreakMinutes: number;
    netWorkingMinutes: number;
    presenceMinutes: number;
    breakCount: number;
    arrivalCount: number;
    departureCount: number;
    status: SmartGeoHistoryStatus;
    reviewRequired: boolean;
    reviewReasons: string[];
    dailyVerificationMissing: boolean;
    issues: string[];
    rejectedEventCount: number;
  };
  breaks: SmartGeoHistoryBreak[];
  events: SmartGeoHistoryEvent[];
  officialAttendanceNotice: string;
}
