"use client";

// Breach response on the Audit Log page: sign every account out at once. Shown only to people who may edit settings. Asks for a
// reason (kept in the audit log) and the typed words SIGN OUT EVERYONE, because it interrupts every person using the app.

import { useEffect, useRef, useState } from "react";
import { useT } from "@/hooks/useI18n";
import { usePermission } from "@/hooks/usePermission";
import { SIGN_OUT_EVERYONE_CONFIRMATION, useSignOutEveryone } from "@/hooks/useSignOutEveryone";

export default function EmergencySignOutCard() {
  const t = useT();
  const canEdit = usePermission("settings.edit");
  const { isWorking, result, problem, signOutEveryone } = useSignOutEveryone();
  const [isOpen, setIsOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const reasonRef = useRef<HTMLInputElement>(null);
  // Opening the form moves focus into it, so a keyboard or screen-reader user lands on the first field.
  useEffect(() => { if (isOpen) reasonRef.current?.focus(); }, [isOpen]);
  if (!canEdit) return null;

  const isConfirmed = confirmation.trim().toUpperCase() === SIGN_OUT_EVERYONE_CONFIRMATION && reason.trim().length > 0;

  return (
    <section className="card" style={{ padding: 18, marginBottom: 16, borderLeft: "4px solid var(--error)" }} aria-labelledby="emergency-sign-out-title">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <div>
          <h2 id="emergency-sign-out-title" style={{ fontSize: 15, fontWeight: 700, margin: 0 }}>
            <i className="ti ti-alert-triangle" aria-hidden="true" style={{ color: "var(--error)" }} /> {t("Suspected security breach?")}
          </h2>
          <p style={{ margin: "4px 0 0", fontSize: 13, color: "var(--on-variant)" }}>
            {t("Sign every account out at once. Everyone, including you, must sign in again with their password. Recorded in this log.")}
          </p>
        </div>
        {!isOpen && !result && (
          <button type="button" className="btn btn-ghost" onClick={() => setIsOpen(true)}>{t("Sign out everyone")}</button>
        )}
      </div>

      {result && (
        <p role="status" style={{ margin: "12px 0 0", fontSize: 13.5 }}>
          {t("Done: {count} sessions ended. You will be asked to sign in again shortly.", { count: result.sessions_ended })}
        </p>
      )}

      {isOpen && !result && (
        <form
          style={{ display: "grid", gap: 10, marginTop: 14, maxWidth: 520 }}
          onSubmit={event => { event.preventDefault(); if (isConfirmed) void signOutEveryone(confirmation, reason); }}
        >
          <label className="field-label" htmlFor="emergency-reason">{t("Reason (kept in the audit log)")}</label>
          <input id="emergency-reason" ref={reasonRef} className="field-input" value={reason} maxLength={500} onChange={event => setReason(event.target.value)} />
          <label className="field-label" htmlFor="emergency-confirm">{t("Type {words} to confirm", { words: SIGN_OUT_EVERYONE_CONFIRMATION })}</label>
          <input id="emergency-confirm" className="field-input" value={confirmation} autoComplete="off" onChange={event => setConfirmation(event.target.value)} />
          {problem && <div role="alert" className="field-error-msg">{problem}</div>}
          <div style={{ display: "flex", gap: 8 }}>
            <button type="submit" className="btn btn-filled" disabled={!isConfirmed || isWorking} style={{ background: "var(--error)" }}>
              {isWorking ? t("Signing everyone out…") : t("Sign out everyone now")}
            </button>
            <button type="button" className="btn btn-ghost" onClick={() => { setIsOpen(false); setReason(""); setConfirmation(""); }}>{t("Cancel")}</button>
          </div>
        </form>
      )}
    </section>
  );
}
