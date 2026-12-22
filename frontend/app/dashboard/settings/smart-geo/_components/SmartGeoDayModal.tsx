"use client";

// HR: one employee's Smart Geo day. Pick a date; see times in and out and every stay. No locations are shown here.
import { useState } from "react";
import Modal from "@/components/Modal";
import SmartGeoDayView from "@/components/smartGeo/SmartGeoDayView";
import { useT } from "@/hooks/useI18n";
import { useEmployeeSmartGeoDay } from "@/hooks/useSmartGeoDay";
import AttendanceDatePicker from "@/app/dashboard/attendance/_components/AttendanceDatePicker";
import { localISODate } from "@/app/dashboard/attendance/_components/monthView";

interface SmartGeoDayModalProps {
  employeeId: string;
  employeeName: string;
  onClose: () => void;
}

export default function SmartGeoDayModal({ employeeId, employeeName, onClose }: SmartGeoDayModalProps) {
  const t = useT();
  const todayISO = localISODate();
  const [date, setDate] = useState(todayISO);
  const { day, loading, error } = useEmployeeSmartGeoDay(employeeId, date);

  return (
    <Modal title={t("Smart Geo day: {name}", { name: employeeName })} onClose={onClose} maxWidth={640} footer={<button className="btn btn-filled" onClick={onClose}>{t("Done")}</button>}>
      <div style={{ marginBottom: 14 }}><AttendanceDatePicker date={date} todayISO={todayISO} onChange={setDate} /></div>
      <SmartGeoDayView day={day} isLoading={loading} hasError={Boolean(error)} />
    </Modal>
  );
}
