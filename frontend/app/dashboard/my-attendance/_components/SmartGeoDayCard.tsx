"use client";

// The employee's own Smart Geo day on My Attendance. It appears only when Smart Geo is switched on for them.
import { useState } from "react";
import SmartGeoDayView from "@/components/smartGeo/SmartGeoDayView";
import { useT } from "@/hooks/useI18n";
import { useMySmartGeoDay } from "@/hooks/useSmartGeoDay";
import AttendanceDatePicker from "@/app/dashboard/attendance/_components/AttendanceDatePicker";
import { localISODate } from "@/app/dashboard/attendance/_components/monthView";

export default function SmartGeoDayCard() {
  const t = useT();
  const todayISO = localISODate();
  const [date, setDate] = useState(todayISO);
  const { isEnabled, day, loading, error } = useMySmartGeoDay(date);
  if (!isEnabled) return null;

  return (
    <div className="card" style={{ marginTop: 16 }}>
      <div className="card-header"><div className="card-title"><i className="ti ti-map-pin" /> {t("My Smart Geo day")}</div></div>
      <div className="card-body">
        <div style={{ marginBottom: 14 }}><AttendanceDatePicker date={date} todayISO={todayISO} onChange={setDate} /></div>
        <SmartGeoDayView day={day} isLoading={loading} hasError={Boolean(error)} />
      </div>
    </div>
  );
}
