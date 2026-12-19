"use client";

// Shows a new phone code once. The screen keeps it only while this window is open; closing it forgets it, and the server cannot show it again.
import Modal from "@/components/Modal";
import { useT } from "@/hooks/useI18n";
import type { SmartGeoEnrollment } from "@/types/smartGeo";

/** What to tell HR about the email that goes with the code. The code above is always shown, so a failed email loses nothing. */
function emailNotice(status: SmartGeoEnrollment["emailStatus"], name: string, t: (text: string, values?: Record<string, string | number>) => string): string | null {
  if (status === "sent") return t("The code was also emailed to {name}.", { name });
  if (status === "failed") return t("The email could not be sent. Give the code to {name} yourself.", { name });
  if (status === "no_email") return t("{name} has no email address. Give the code to {name} yourself.", { name });
  return null;
}

interface EnrollmentCodeModalProps {
  employeeName: string;
  enrollment: SmartGeoEnrollment;
  onClose: () => void;
}

export default function EnrollmentCodeModal({ employeeName, enrollment, onClose }: EnrollmentCodeModalProps) {
  const t = useT();
  const expires = new Date(enrollment.enrollmentExpiresAt).toLocaleString();
  const notice = emailNotice(enrollment.emailStatus, employeeName, t);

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
      {notice && <p role="status" style={{ fontSize: 12.5, marginBottom: 0, color: enrollment.emailStatus === "sent" ? "var(--on-variant)" : "var(--error)" }}>{notice}</p>}
      <p style={{ fontSize: 12.5, color: "var(--on-variant)" }}>{t("Valid until {time}. It locks after 5 wrong tries. This window is the only place it is shown.", { time: expires })}</p>
    </Modal>
  );
}
