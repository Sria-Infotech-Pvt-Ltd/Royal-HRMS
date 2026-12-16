"use client";

// Multiple previous-experience records — one shared editor for the
// onboarding form, the HR Employee Details page and (read-only) My Profile.
// Rules live in lib/experienceRecords.ts; the backend checks them again.

import {
  emptyExperience,
  experiencePeriod,
  MAX_EXPERIENCE_RECORDS,
  moveExperience,
  type ExperienceRecord,
} from "@/lib/experienceRecords";

interface EditorProps {
  records:   ExperienceRecord[];
  onChange:  (records: ExperienceRecord[]) => void;
  disabled?: boolean;
  /** Previous employer is required (onboarding settings) and not a fresher. */
  required?: boolean;
  invalid?:  boolean;
}

const INVALID_STYLE = { borderColor: "var(--error, #dc2626)" };

export function ExperienceRecordsEditor({ records, onChange, disabled, required, invalid }: EditorProps) {
  function update(index: number, patch: Partial<ExperienceRecord>) {
    onChange(records.map((r, i) => (i === index ? { ...r, ...patch } : r)));
  }

  return (
    <div data-testid="experience-editor" style={{ display: "flex", flexDirection: "column", gap: 12, marginTop: 8 }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        <span className="field-label" style={{ margin: 0 }}>
          Previous Experience
          {required && <span style={{ color: "var(--error, #dc2626)" }}> *</span>}
        </span>
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          disabled={disabled || records.length >= MAX_EXPERIENCE_RECORDS}
          onClick={() => onChange([...records, emptyExperience()])}
        >
          <i className="ti ti-plus" /> Add Experience
        </button>
      </div>

      {records.length === 0 && (
        <p style={{ fontSize: ".82rem", color: "var(--on-variant)", margin: 0 }}>
          No previous experience added{required ? " — add at least one." : "."}
        </p>
      )}
      {invalid && required && !records[0]?.employer.trim() && (
        <p role="alert" style={{ fontSize: ".78rem", color: "var(--error, #dc2626)", margin: 0 }}>
          Previous Employer is required.
        </p>
      )}

      {records.map((r, i) => (
        <div key={i} data-testid="experience-record" className="rounded-lg border border-[var(--outline-v)]"
          style={{ padding: 12, ...(invalid && i === 0 && !r.employer.trim() ? INVALID_STYLE : {}) }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 8 }}>
            <strong style={{ fontSize: ".85rem" }}>Experience {i + 1}</strong>
            <span style={{ display: "flex", gap: 4 }}>
              <button type="button" className="btn btn-ghost btn-sm" title="Move up" aria-label={`Move experience ${i + 1} up`}
                disabled={disabled || i === 0} onClick={() => onChange(moveExperience(records, i, -1))}>
                <i className="ti ti-arrow-up" />
              </button>
              <button type="button" className="btn btn-ghost btn-sm" title="Move down" aria-label={`Move experience ${i + 1} down`}
                disabled={disabled || i === records.length - 1} onClick={() => onChange(moveExperience(records, i, 1))}>
                <i className="ti ti-arrow-down" />
              </button>
              <button type="button" className="btn btn-ghost btn-sm" title="Remove" aria-label={`Remove experience ${i + 1}`}
                disabled={disabled} onClick={() => onChange(records.filter((_, j) => j !== i))}>
                <i className="ti ti-trash" />
              </button>
            </span>
          </div>
          <div className="field-group-row">
            <div className="field-group">
              <label className="field-label">Employer<span style={{ color: "var(--error, #dc2626)" }}> *</span></label>
              <input className="field-input" value={r.employer} maxLength={200} disabled={disabled}
                aria-label={`Experience ${i + 1} employer`}
                onChange={e => update(i, { employer: e.target.value })} placeholder="Company name" />
            </div>
            <div className="field-group">
              <label className="field-label">Designation</label>
              <input className="field-input" value={r.designation} maxLength={200} disabled={disabled}
                aria-label={`Experience ${i + 1} designation`}
                onChange={e => update(i, { designation: e.target.value })} placeholder="Job title" />
            </div>
            <div className="field-group">
              <label className="field-label">From</label>
              <input type="date" className="field-input" value={r.from_date ?? ""} disabled={disabled}
                aria-label={`Experience ${i + 1} from date`}
                onChange={e => update(i, { from_date: e.target.value || null })} />
            </div>
            <div className="field-group">
              <label className="field-label">To</label>
              <input type="date" className="field-input" value={r.to_date ?? ""} disabled={disabled}
                aria-label={`Experience ${i + 1} to date`}
                onChange={e => update(i, { to_date: e.target.value || null })} />
            </div>
          </div>
          <div className="field-group">
            <label className="field-label">Reason for Leaving</label>
            <textarea className="field-input" rows={2} value={r.leaving_reason} maxLength={2000} disabled={disabled}
              aria-label={`Experience ${i + 1} reason for leaving`}
              onChange={e => update(i, { leaving_reason: e.target.value })} />
          </div>
        </div>
      ))}
    </div>
  );
}

export function ExperienceRecordsList({ records, emptyText = "No previous experience recorded." }: {
  records: ExperienceRecord[];
  emptyText?: string;
}) {
  if (records.length === 0) {
    return <p style={{ fontSize: ".85rem", color: "var(--on-variant)", margin: 0 }}>{emptyText}</p>;
  }
  return (
    <ol data-testid="experience-list" style={{ listStyle: "none", padding: 0, margin: 0, display: "flex", flexDirection: "column", gap: 10 }}>
      {records.map((r, i) => (
        <li key={r.id ?? i} style={{ borderLeft: "3px solid var(--primary)", paddingLeft: 10 }}>
          <div style={{ fontWeight: 600, fontSize: ".9rem" }}>
            {r.designation ? `${r.designation} · ` : ""}{r.employer || "—"}
          </div>
          {experiencePeriod(r) && (
            <div style={{ fontSize: ".8rem", color: "var(--on-variant)" }}>{experiencePeriod(r)}</div>
          )}
          {r.leaving_reason && (
            <div style={{ fontSize: ".8rem", color: "var(--on-variant)" }}>Reason for leaving: {r.leaving_reason}</div>
          )}
        </li>
      ))}
    </ol>
  );
}
