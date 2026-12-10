"use client";

// Who on the payroll committee approved or sent back the current calculation, and when; shared by the payroll wizard and Approvals.

import { useT } from "@/hooks/useI18n";
import { formatDateTime } from "@/lib/formatDate";
import type { CommitteeDecision } from "@/types/payrollCommittee";

interface Props {
  decisions: CommitteeDecision[];
  supersededCount: number;
}

export default function CommitteeDecisionTrail({ decisions, supersededCount }: Props) {
  const t = useT();
  return (
    <div>
      <div style={{ fontSize: 12, fontWeight: 700, color: "var(--on-variant)", textTransform: "uppercase", letterSpacing: ".05em", marginBottom: 8 }}>
        {t("Committee decisions")}
      </div>
      {decisions.length === 0 ? (
        <div style={{ fontSize: 13, color: "var(--on-variant)" }}>{t("No committee member has decided yet.")}</div>
      ) : (
        <ol style={{ listStyle: "none", margin: 0, padding: 0, display: "flex", flexDirection: "column", gap: 8 }}>
          {decisions.map(decision => (
            <li
              key={decision.id}
              style={{
                display: "flex", gap: 10, alignItems: "flex-start", padding: "10px 14px", borderRadius: "var(--radius)",
                border: `1.5px solid ${decision.is_approved ? "var(--success)" : "var(--warn)"}`,
              }}
            >
              <i
                className={`ti ${decision.is_approved ? "ti-circle-check" : "ti-arrow-back-up"}`}
                style={{ fontSize: 18, color: decision.is_approved ? "var(--success)" : "var(--warn)" }}
                aria-hidden="true"
              />
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontSize: 13, fontWeight: 600 }}>
                  {decision.is_approved
                    ? t("{name} approved", { name: decision.member_name })
                    : t("{name} sent it back", { name: decision.member_name })}
                </div>
                <div style={{ fontSize: 11, color: "var(--on-variant)", marginTop: 2 }}>{formatDateTime(decision.created_at)}</div>
                {decision.note && <div style={{ fontSize: 13, marginTop: 6, whiteSpace: "pre-wrap" }}>{decision.note}</div>}
              </div>
            </li>
          ))}
        </ol>
      )}
      {supersededCount > 0 && (
        <div style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 8 }}>
          <i className="ti ti-history" style={{ marginRight: 6 }} aria-hidden="true" />
          {t("{count} earlier decision(s) ended when the payroll was recalculated.", { count: supersededCount })}
        </div>
      )}
    </div>
  );
}
