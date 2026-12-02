"use client";

// "Punch patterns to review": people whose recent face punches look unusual, so HR can follow up instead of the
// employee silently retrying (or someone quietly punching for a colleague). Read-only; selecting a row opens that
// employee's Face ID on this page.
import { useT } from "@/hooks/useI18n";
import { useFaceAnomalies } from "@/hooks/useFaceAnomalies";
import type { FaceAnomaly, FaceAnomalyFlag } from "@/types/faceRegistration";

interface FaceAnomaliesCardProps {
  onSelect: (anomaly: FaceAnomaly) => void;
}

const DAYS = 7;

const FLAG_LABEL: Record<FaceAnomalyFlag, string> = {
  repeated_refusals: "Refused {count} times",
  lockouts: "Locked out {count} times",
  borderline: "{count} borderline face results",
  new_device: "{count} new device(s)",
  location_jump: "{count} impossible location jump(s)",
};

export default function FaceAnomaliesCard({ onSelect }: FaceAnomaliesCardProps) {
  const t = useT();
  const { anomalies, total, isLoading, error } = useFaceAnomalies(DAYS, true);

  return (
    <div className="card" style={{ marginBottom: 16, padding: 20 }}>
      <h3 style={{ margin: 0, fontSize: 15 }}>{t("Punch patterns to review")}</h3>
      <p style={{ margin: "4px 0 12px", fontSize: 13, color: "var(--text-secondary)" }}>
        {t("Last {days} days: people with repeated face refusals, lockouts, borderline results, a new device or an impossible location jump.", { days: DAYS })}
      </p>
      {isLoading && <p style={{ fontSize: 13 }}>{t("Loading…")}</p>}
      {error && <p style={{ fontSize: 13, color: "var(--error)" }}>{error}</p>}
      {!isLoading && !error && total === 0 && (
        <p style={{ fontSize: 13, color: "var(--text-secondary)" }}>{t("Nothing unusual in the last {days} days.", { days: DAYS })}</p>
      )}
      {anomalies.length > 0 && (
        <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: 8 }}>
          {anomalies.map(anomaly => (
            <li key={anomaly.employee_uuid}>
              <button
                type="button" onClick={() => onSelect(anomaly)}
                style={{ width: "100%", textAlign: "left", border: "1px solid var(--border)", borderRadius: 10, padding: "10px 12px", background: "var(--surface)", cursor: "pointer" }}
              >
                <strong style={{ fontSize: 13 }}>{anomaly.employee_name || t("Unnamed employee")}</strong>
                <span style={{ fontSize: 12, color: "var(--text-secondary)", marginLeft: 6 }}>
                  {anomaly.employee_id || t("No employee ID")}{anomaly.branch ? ` · ${anomaly.branch}` : ""}
                </span>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 6 }}>
                  {(Object.entries(anomaly.flags) as [FaceAnomalyFlag, number][]).map(([flag, count]) => (
                    <span key={flag} className="badge badge-warn">{t(FLAG_LABEL[flag], { count })}</span>
                  ))}
                </div>
              </button>
            </li>
          ))}
        </ul>
      )}
      {total > anomalies.length && (
        <p style={{ fontSize: 12, color: "var(--text-secondary)", marginTop: 8 }}>
          {t("Showing {shown} of {total}. Run face_anomaly_report on the server for the full list.", { shown: anomalies.length, total })}
        </p>
      )}
    </div>
  );
}
