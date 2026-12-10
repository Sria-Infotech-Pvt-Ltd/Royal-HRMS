"use client";

// One labelled on/off switch in a settings card (the in-app feature switches). A real button with role="switch", so it
// works with the keyboard and screen readers; disabled while saving, without edit permission, or when the server
// overrides it (the note then says why).
import type { ReactNode } from "react";

interface SwitchSettingRowProps {
  label: string;
  description: string;
  checked: boolean;
  onChange: (next: boolean) => void;
  disabled?: boolean;
  busy?: boolean;
  /** Shown under the description, e.g. "Set by the server" - why the switch cannot be changed here. */
  note?: ReactNode;
}

export default function SwitchSettingRow({ label, description, checked, onChange, disabled = false, busy = false, note }: SwitchSettingRowProps) {
  const isBlocked = disabled || busy;
  return (
    <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 16, padding: "12px 0", borderBottom: "1px solid var(--outline-v)" }}>
      <div style={{ minWidth: 0 }}>
        <div style={{ fontSize: 13.5, fontWeight: 600, color: "var(--on-bg)" }}>{label}</div>
        <div style={{ fontSize: 12.5, color: "var(--on-variant)", marginTop: 2 }}>{description}</div>
        {note && <div style={{ fontSize: 12, color: "var(--warn, #B45309)", marginTop: 4 }}>{note}</div>}
      </div>
      <button
        type="button" role="switch" aria-checked={checked} aria-label={label} aria-busy={busy || undefined}
        disabled={isBlocked} onClick={() => onChange(!checked)}
        style={{
          width: 40, height: 22, borderRadius: 999, border: 0, padding: 2, flexShrink: 0, marginTop: 2,
          cursor: busy ? "wait" : isBlocked ? "not-allowed" : "pointer", opacity: disabled ? 0.5 : 1,
          background: checked ? "var(--primary)" : "var(--outline-v)", transition: "background .18s ease",
          display: "inline-flex", alignItems: "center", justifyContent: checked ? "flex-end" : "flex-start",
        }}
      >
        <span aria-hidden="true" style={{ width: 18, height: 18, borderRadius: "50%", background: "var(--surface)", boxShadow: "0 1px 3px rgba(0,0,0,.3)" }} />
      </button>
    </div>
  );
}
