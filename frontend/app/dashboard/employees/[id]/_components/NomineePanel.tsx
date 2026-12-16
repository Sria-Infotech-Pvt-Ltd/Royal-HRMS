"use client";

// Nominee Details on HR's Employee Details (below Emergency Contact). Loads and
// saves the employee's nominees on its own (GET/PUT /employees/<id>/nominees/),
// separately from the profile form, so the profile Save never overwrites them
// and existing employees can get nominees without repeating onboarding.
// Editing needs employees.edit; the backend enforces that and the employee's
// branch/team scope.

import { useEffect, useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { NomineeRecordsEditor, NomineeRecordsList } from "@/components/NomineeRecordsEditor";
import { nomineePayload, nomineeProblem, type NomineeRecord } from "@/lib/nomineeRecords";

interface Props {
  employeeId: string;
  canEdit:    boolean;
}

export default function NomineePanel({ employeeId, canEdit }: Props) {
  const [records, setRecords] = useState<NomineeRecord[] | null>(null);
  const [draft,   setDraft]   = useState<NomineeRecord[]>([]);
  const [editing, setEditing] = useState(false);
  const [saving,  setSaving]  = useState(false);
  const [error,   setError]   = useState("");

  useEffect(() => {
    let cancelled = false;
    clientApi.get<{ data: { nominees: NomineeRecord[] } }>(API.employees.nominees(employeeId))
      .then(r => { if (!cancelled) setRecords(r.data?.data?.nominees ?? []); })
      .catch((err: unknown) => {
        if (!cancelled) {
          setRecords([]);
          setError((err as { message?: string })?.message || "Could not load nominee details.");
        }
      });
    return () => { cancelled = true; };
  }, [employeeId]);

  async function save() {
    const problem = nomineeProblem(draft);
    if (problem) { setError(problem); return; }
    setSaving(true);
    setError("");
    try {
      const r = await clientApi.put<{ data: { nominees: NomineeRecord[] } }>(
        API.employees.nominees(employeeId), { nominees: nomineePayload(draft) },
      );
      setRecords(r.data?.data?.nominees ?? []);
      setEditing(false);
    } catch (err: unknown) {
      setError((err as { message?: string })?.message || "Could not save nominee details.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div data-testid="nominee-panel" className="bg-white rounded-xl border border-[var(--outline-v)]"
      style={{ padding: 16, marginTop: 16 }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 12 }}>
        <div style={{ fontWeight: 600, fontSize: 14 }}>
          <i className="ti ti-users" style={{ marginRight: 6 }} />Nominee Details
        </div>
        {canEdit && records !== null && !editing && (
          <button type="button" className="btn btn-ghost btn-sm"
            onClick={() => { setDraft(records.map(r => ({ ...r }))); setEditing(true); setError(""); }}>
            <i className="ti ti-pencil" /> Edit
          </button>
        )}
      </div>

      {records === null ? (
        <div className="text-[13px] text-[var(--on-variant)]">
          <i className="ti ti-loader-2 animate-spin" /> Loading…
        </div>
      ) : editing ? (
        <>
          <NomineeRecordsEditor records={draft} onChange={setDraft} disabled={saving} />
          <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, marginTop: 12 }}>
            <button type="button" className="btn btn-ghost" disabled={saving}
              onClick={() => { setEditing(false); setError(""); }}>Cancel</button>
            <button type="button" className="btn btn-filled" disabled={saving} onClick={save}>
              {saving ? <><i className="ti ti-loader-2 animate-spin" /> Saving…</> : "Save Nominees"}
            </button>
          </div>
        </>
      ) : (
        <NomineeRecordsList records={records} />
      )}

      {error && <p role="alert" style={{ fontSize: 13, color: "var(--error)", marginTop: 8 }}>{error}</p>}
    </div>
  );
}
