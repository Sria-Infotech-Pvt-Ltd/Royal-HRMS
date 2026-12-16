"use client";

// Nominee details — one shared editor for the onboarding form and the HR
// Employee Details page, plus a read-only list for My Profile and the HR
// onboarding review drawer. Rules live in lib/nomineeRecords.ts; the backend
// checks them again. Only the full name is required; guardian fields appear
// for minors and stay optional.

import {
  emptyNominee,
  isMinor,
  labelOf,
  MAX_NOMINEES,
  NOMINEE_GENDERS,
  NOMINEE_RELATIONSHIPS,
  NOMINEE_TYPES,
  type NomineeRecord,
} from "@/lib/nomineeRecords";

interface EditorProps {
  records:   NomineeRecord[];
  onChange:  (records: NomineeRecord[]) => void;
  disabled?: boolean;
  /** Nominee Details is required in Onboarding Settings. */
  required?: boolean;
  invalid?:  boolean;
}

const REQ = <span style={{ color: "var(--error, #dc2626)" }}> *</span>;
const INVALID_STYLE = { borderColor: "var(--error, #dc2626)" };

function Select({ value, options, onChange, disabled, label }: {
  value: string; options: { value: string; label: string }[];
  onChange: (v: string) => void; disabled?: boolean; label: string;
}) {
  return (
    <select className="field-input" value={value} disabled={disabled} aria-label={label}
      onChange={e => onChange(e.target.value)}>
      <option value="">Select</option>
      {options.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
}

export function NomineeRecordsEditor({ records, onChange, disabled, required, invalid }: EditorProps) {
  function update(index: number, patch: Partial<NomineeRecord>) {
    onChange(records.map((r, i) => (i === index ? { ...r, ...patch } : r)));
  }

  return (
    <div data-testid="nominee-editor" style={{ display: "flex", flexDirection: "column", gap: 12, marginTop: 8 }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        <span className="field-label" style={{ margin: 0 }}>
          Nominee Details{required && REQ}
        </span>
        <button type="button" className="btn btn-ghost btn-sm"
          disabled={disabled || records.length >= MAX_NOMINEES}
          onClick={() => onChange([...records, emptyNominee()])}>
          <i className="ti ti-plus" /> Add Nominee
        </button>
      </div>

      {records.length === 0 && (
        <p style={{ fontSize: ".82rem", color: "var(--on-variant)", margin: 0 }}>
          No nominees added{required ? " — add at least one." : "."}
        </p>
      )}
      {records.length >= MAX_NOMINEES && (
        <p style={{ fontSize: ".78rem", color: "var(--on-variant)", margin: 0 }}>
          You can add up to {MAX_NOMINEES} nominees.
        </p>
      )}

      {records.map((r, i) => {
        const n = i + 1;
        const minor = isMinor(r.date_of_birth);
        return (
          <div key={i} data-testid="nominee-record" className="rounded-lg border border-[var(--outline-v)]"
            style={{ padding: 12, ...(invalid && !r.full_name.trim() ? INVALID_STYLE : {}) }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 8 }}>
              <strong style={{ fontSize: ".85rem" }}>Nominee {n}</strong>
              <button type="button" className="btn btn-ghost btn-sm" title="Remove" aria-label={`Remove nominee ${n}`}
                disabled={disabled} onClick={() => onChange(records.filter((_, j) => j !== i))}>
                <i className="ti ti-trash" />
              </button>
            </div>
            <div className="field-group-row">
              <div className="field-group">
                <label className="field-label">Full Name{REQ}</label>
                <input className="field-input" value={r.full_name} maxLength={150} disabled={disabled}
                  aria-label={`Nominee ${n} full name`} onChange={e => update(i, { full_name: e.target.value })} />
              </div>
              <div className="field-group">
                <label className="field-label">Relationship</label>
                <Select value={r.relationship} options={NOMINEE_RELATIONSHIPS} disabled={disabled}
                  label={`Nominee ${n} relationship`} onChange={v => update(i, { relationship: v })} />
              </div>
              <div className="field-group">
                <label className="field-label">Date of Birth</label>
                <input type="date" className="field-input" value={r.date_of_birth ?? ""} disabled={disabled}
                  aria-label={`Nominee ${n} date of birth`}
                  onChange={e => update(i, { date_of_birth: e.target.value || null })} />
              </div>
              <div className="field-group">
                <label className="field-label">Gender</label>
                <Select value={r.gender} options={NOMINEE_GENDERS} disabled={disabled}
                  label={`Nominee ${n} gender`} onChange={v => update(i, { gender: v })} />
              </div>
            </div>
            <div className="field-group-row">
              <div className="field-group">
                <label className="field-label">Contact Number</label>
                <input className="field-input" value={r.phone} maxLength={20} disabled={disabled}
                  aria-label={`Nominee ${n} contact number`} onChange={e => update(i, { phone: e.target.value })} />
              </div>
              <div className="field-group">
                <label className="field-label">Nomination Type</label>
                <Select value={r.nomination_type} options={NOMINEE_TYPES} disabled={disabled}
                  label={`Nominee ${n} nomination type`} onChange={v => update(i, { nomination_type: v })} />
              </div>
              {r.nomination_type === "other" && (
                <div className="field-group">
                  <label className="field-label">Specify Type</label>
                  <input className="field-input" value={r.nomination_type_other} maxLength={100} disabled={disabled}
                    aria-label={`Nominee ${n} other nomination type`}
                    onChange={e => update(i, { nomination_type_other: e.target.value })} />
                </div>
              )}
              <div className="field-group">
                <label className="field-label">Nomination %</label>
                <input className="field-input" inputMode="decimal" value={r.percentage ?? ""} disabled={disabled}
                  aria-label={`Nominee ${n} nomination percentage`} placeholder="e.g. 50"
                  onChange={e => update(i, { percentage: e.target.value || null })} />
              </div>
            </div>
            <div className="field-group">
              <label className="field-label">Address</label>
              <textarea className="field-input" rows={2} value={r.address} maxLength={500} disabled={disabled}
                aria-label={`Nominee ${n} address`} onChange={e => update(i, { address: e.target.value })} />
            </div>
            {minor && (
              <div data-testid="nominee-guardian" className="field-group-row">
                <div className="field-group">
                  <label className="field-label">Guardian Name</label>
                  <input className="field-input" value={r.guardian_name} maxLength={150} disabled={disabled}
                    aria-label={`Nominee ${n} guardian name`} onChange={e => update(i, { guardian_name: e.target.value })} />
                </div>
                <div className="field-group">
                  <label className="field-label">Guardian Relationship</label>
                  <input className="field-input" value={r.guardian_relationship} maxLength={50} disabled={disabled}
                    aria-label={`Nominee ${n} guardian relationship`}
                    onChange={e => update(i, { guardian_relationship: e.target.value })} />
                </div>
                <div className="field-group">
                  <label className="field-label">Guardian Contact</label>
                  <input className="field-input" value={r.guardian_phone} maxLength={20} disabled={disabled}
                    aria-label={`Nominee ${n} guardian contact number`}
                    onChange={e => update(i, { guardian_phone: e.target.value })} />
                </div>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

export function NomineeRecordsList({ records, emptyText = "No nominees recorded." }: {
  records: NomineeRecord[];
  emptyText?: string;
}) {
  if (records.length === 0) {
    return <p style={{ fontSize: ".85rem", color: "var(--on-variant)", margin: 0 }}>{emptyText}</p>;
  }
  const muted = { fontSize: ".8rem", color: "var(--on-variant)" };
  return (
    <ol data-testid="nominee-list" style={{ listStyle: "none", padding: 0, margin: 0, display: "flex", flexDirection: "column", gap: 10 }}>
      {records.map((r, i) => {
        const type = r.nomination_type === "other"
          ? (r.nomination_type_other || "Other") : labelOf(NOMINEE_TYPES, r.nomination_type);
        const facts = [
          labelOf(NOMINEE_RELATIONSHIPS, r.relationship),
          labelOf(NOMINEE_GENDERS, r.gender),
          r.date_of_birth ? `DOB ${r.date_of_birth}` : "",
        ].filter(Boolean).join(" · ");
        const nomination = [type, r.percentage ? `${Number(r.percentage)}%` : ""].filter(Boolean).join(" · ");
        const guardian = [r.guardian_name, r.guardian_relationship, r.guardian_phone].filter(Boolean).join(" · ");
        return (
          <li key={r.id ?? i} style={{ borderLeft: "3px solid var(--primary)", paddingLeft: 10 }}>
            <div style={{ fontWeight: 600, fontSize: ".9rem" }}>{r.full_name || "—"}</div>
            {facts && <div style={muted}>{facts}</div>}
            {nomination && <div style={muted}>Nomination: {nomination}</div>}
            {r.phone && <div style={muted}>Contact: {r.phone}</div>}
            {r.address && <div style={muted}>Address: {r.address}</div>}
            {guardian && <div style={muted}>Guardian: {guardian}</div>}
          </li>
        );
      })}
    </ol>
  );
}
