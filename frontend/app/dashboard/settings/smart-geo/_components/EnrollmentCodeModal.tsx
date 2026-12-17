"use client";

// Shows a new phone code once. The screen keeps it only while this window is open; closing it forgets it, and the server cannot show it again.
import Modal from "@/components/Modal";
import { useT } from "@/hooks/useI18n";
import type { SmartGeoEnrollment } from "@/types/smartGeo";

interface EnrollmentCodeModalProps {
  employeeName: string;
  enrollment: SmartGeoEnrollment;
  onClose: () => void;
}

export default function EnrollmentCodeModal({ employeeName, enrollment, onClose }: EnrollmentCodeModalProps) {
  const t = useT();
  const expires = new Date(enrollment.enrollmentExpiresAt).toLocaleString();

  return (
    <Modal
      title={t("Phone code")} onClose={onClose} maxWidth={420}
      footer={<button className="btn btn-filled" onClick={onClose}>{t("Done")}</button>}
    >
      <p style={{ fontSize: 13, marginTop: 0 }}>{t("Give this code to {name} in person or by phone. It works once.", { name: employeeName })}</p>
      <div
        aria-label={t("Phone code")}
        style={{ fontSize: 28, fontWeight: 700, letterSpacing: 4, textAlign: "center", padding: "16px 0", border: "1px dashed var(--outline-v)", borderRadius: 8 }}
      >
        {enrollment.enrollmentCode}
      </div>
      <p style={{ fontSize: 12.5, color: "var(--on-variant)" }}>{t("Valid until {time}. It locks after 5 wrong tries. This window is the only place it is shown.", { time: expires })}</p>
    </Modal>
  );
}
