"use client";

// Settings → Notice Period → Automatic separation. Off by default. When a start
// date is set (and the server allows it), employees whose approved last working
// day is on or after that date are separated automatically the day after it.
// Earlier separations stay in the HR backlog. Needs settings.edit to change.

import { useEffect, useState } from "react";
import clientApi from "@/lib/clientApi";
import { useFetch } from "@/hooks/useFetch";
import { formatNoticeDate } from "@/lib/noticePeriod";
import type { SeparationSettingsData } from "@/types/separation";

export default function AutoSeparationCard({ canEdit }: { canEdit: boolean }) {
  const { data, loading, error, refetch } = useFetch<SeparationSettingsData>("/separation/settings/");
  const [value,   setValue]   = useState("");
  const [saving,  setSaving]  = useState(false);
  const [message, setMessage] = useState<{ kind: "error" | "success"; text: string } | null>(null);
  const [confirming, setConfirming] = useState(false);

  useEffect(() => { setValue(data?.auto_separation_from ?? ""); }, [data?.auto_separation_from]);

  if (loading && !data) return null;
  if (error || !data) return null; // viewer without access: show nothing

  const current = data.auto_separation_from ?? "";
  const dirty = value !== current;

  async function save(next: string) {
    setSaving(true); setMessage(null);
    try {
      await clientApi.put("/separation/settings/", { auto_separation_from: next || null });
      setMessage({ kind: "success", text: next ? "Automatic separation start date saved." : "Automatic separation turned off." });
      setConfirming(false);
      refetch();
    } catch (err: unknown) {
      const text = (err as { response?: { data?: { message?: string } }; message?: string })
        ?.response?.data?.message ?? (err as { message?: string })?.message ?? "Could not save.";
      setMessage({ kind: "error", text });
    } finally { setSaving(false); }
  }

  return (
    <div className="card mb-16">
      <div className="card-header">
        <span className="card-title"><i className="ti ti-user-off" /> Automatic Separation</span>
        <span className={`badge ${data.active ? "badge-success" : "badge-neutral"}`}>{data.active ? "On" : "Off"}</span>
      </div>
      <div className="card-body">
        <p style={{ fontSize: 13, color: "var(--on-variant)", marginBottom: 12 }}>
          When on, an employee whose approved last working day is on or after the start date is separated automatically
          at 00:05 the next day: their account is deactivated and they are signed out. Separations before the start date
          are not processed automatically; HR reviews them from the backlog on the Separation &amp; Exit page.
        </p>

        {!data.server_allowed && (
          <div className="alert alert-info mb-16">
            <i className="ti ti-info-circle" /> Automatic separation is not yet available on this server.
          </div>
        )}

        {data.auto_separation_from && (
          <div style={{ fontSize: 13, marginBottom: 12 }}>
            Start date: <strong>{formatNoticeDate(data.auto_separation_from)}</strong>
            {!data.server_allowed && " (inactive until the server allows it)"}
          </div>
        )}

        {canEdit && (data.server_allowed || current) && (
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            {data.server_allowed && (
              <input type="date" className="field-input" style={{ width: 180 }} value={value}
                onChange={e => { setValue(e.target.value); setConfirming(false); setMessage(null); }}
                aria-label="Automatic separation start date" />
            )}
            {data.server_allowed && dirty && value && !confirming && (
              <button className="btn btn-filled btn-sm" disabled={saving} onClick={() => setConfirming(true)}>Save</button>
            )}
            {confirming && (
              <>
                <span style={{ fontSize: 12 }}>Employees will be separated automatically from {formatNoticeDate(value)}. Continue?</span>
                <button className="btn btn-danger btn-sm" disabled={saving} onClick={() => save(value)}>
                  {saving ? "Saving…" : "Yes, turn on"}
                </button>
                <button className="btn btn-ghost btn-sm" disabled={saving} onClick={() => setConfirming(false)}>Cancel</button>
              </>
            )}
            {current && (
              <button className="btn btn-ghost btn-sm" disabled={saving} onClick={() => save("")}>Turn off</button>
            )}
          </div>
        )}
        {!canEdit && (
          <div style={{ fontSize: 12, color: "var(--on-variant)" }}>Changing this needs permission to edit settings.</div>
        )}
        {message && (
          <div className={message.kind === "error" ? "field-error" : ""} role={message.kind === "error" ? "alert" : undefined}
            style={message.kind === "success" ? { fontSize: 12, color: "var(--success)", marginTop: 8 } : { marginTop: 8 }}>
            {message.text}
          </div>
        )}
      </div>
    </div>
  );
}
