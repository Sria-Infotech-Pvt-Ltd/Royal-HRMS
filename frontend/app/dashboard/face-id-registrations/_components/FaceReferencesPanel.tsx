"use client";

// Extra face references for the selected employee: when each was learned, when it last matched, and a way to switch
// one off (with a reason) if HR doubts it. The approved registration itself is always reference #1 and is not listed.
import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import { useFaceTemplates } from "@/hooks/useFaceTemplates";
import { formatDate } from "@/lib/formatDate";
import type { FaceTemplate } from "@/types/faceRegistration";

interface FaceReferencesPanelProps {
  employeeUuid: string;
}

const MIN_REASON_LENGTH = 3;

function sourceLabel(template: FaceTemplate): string {
  return template.source === "auto_punch" ? "Learned from a confident punch" : "New face model reference";
}

export default function FaceReferencesPanel({ employeeUuid }: FaceReferencesPanelProps) {
  const t = useT();
  const { templates, isLoading, error, actionError, savingId, deactivate } = useFaceTemplates(employeeUuid);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [reason, setReason] = useState("");

  async function confirmSwitchOff(template: FaceTemplate) {
    if (await deactivate(template, reason.trim())) {
      setEditingId(null);
      setReason("");
    }
  }

  return (
    <div className="card" style={{ marginTop: 16, padding: 20 }}>
      <h3 style={{ margin: 0, fontSize: 15 }}>{t("Extra face references")}</h3>
      <p style={{ margin: "4px 0 12px", fontSize: 13, color: "var(--text-secondary)" }}>
        {t("Learned automatically from very confident punches, to help the same person on another device or in other light. The approved registration always stays the main reference.")}
      </p>

      {isLoading && <p style={{ fontSize: 13 }}>{t("Loading…")}</p>}
      {error && <p style={{ fontSize: 13, color: "var(--error)" }}>{error}</p>}
      {!isLoading && !error && templates.length === 0 && (
        <p style={{ fontSize: 13, color: "var(--text-secondary)" }}>{t("No extra references yet.")}</p>
      )}
      {actionError && <p style={{ fontSize: 13, color: "var(--error)" }}>{actionError}</p>}

      {templates.length > 0 && (
        <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: 8 }}>
          {templates.map(template => (
            <li key={template.id} style={{ border: "1px solid var(--border)", borderRadius: 10, padding: "10px 12px" }}>
              <div style={{ display: "flex", justifyContent: "space-between", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
                <div style={{ fontSize: 13 }}>
                  <strong>{t(sourceLabel(template))}</strong>
                  <span className={`badge ${template.is_active ? "badge-success" : "badge-neutral"}`} style={{ marginLeft: 8 }}>
                    {template.is_active ? t("Active") : t("Switched off")}
                  </span>
                  <div style={{ color: "var(--text-secondary)", marginTop: 2 }}>
                    {t("Learned {date}", { date: formatDate(template.created_at) })}
                    {template.last_matched_at ? ` · ${t("last used {date}", { date: formatDate(template.last_matched_at) })}` : ""}
                    {template.anchor_distance !== null ? ` · ${t("closeness {value}", { value: template.anchor_distance.toFixed(2) })}` : ""}
                  </div>
                  {!template.is_active && template.deactivation_reason && (
                    <div style={{ color: "var(--text-secondary)", marginTop: 2 }}>
                      {t("Switched off by {name}: {reason}", { name: template.deactivated_by_name || t("HR"), reason: template.deactivation_reason })}
                    </div>
                  )}
                </div>
                {template.is_active && editingId !== template.id && (
                  <button type="button" className="btn btn-outline btn-sm" onClick={() => { setEditingId(template.id); setReason(""); }}>
                    {t("Switch off")}
                  </button>
                )}
              </div>

              {editingId === template.id && (
                <div style={{ display: "flex", gap: 8, marginTop: 10, flexWrap: "wrap" }}>
                  <input
                    className="field-input" style={{ flex: "1 1 220px" }} value={reason} maxLength={200}
                    placeholder={t("Why switch it off? (required)")} aria-label={t("Reason for switching the reference off")}
                    onChange={event => setReason(event.target.value)}
                  />
                  <button
                    type="button" className="btn btn-filled btn-sm" disabled={reason.trim().length < MIN_REASON_LENGTH || savingId === template.id}
                    onClick={() => void confirmSwitchOff(template)}
                  >
                    {savingId === template.id ? t("Saving…") : t("Confirm")}
                  </button>
                  <button type="button" className="btn btn-outline btn-sm" onClick={() => setEditingId(null)}>{t("Cancel")}</button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
