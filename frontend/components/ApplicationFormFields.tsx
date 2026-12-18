"use client";

// Renders an application form's fields. Used by the public /apply page and by
// the HR preview, so HR sees exactly what candidates see.

import type { Answers, AnswerValue, PublicField } from "@/lib/applicationForms";

interface Props {
  fields:     PublicField[];
  answers:    Answers;
  onChange:   (key: string, value: AnswerValue) => void;
  resume:     File | null;
  onResume:   (file: File | null) => void;
  errors:     Record<string, string>;
  accept?:    string;
  disabled?:  boolean;
}

const INPUT_TYPES: Partial<Record<PublicField["type"], string>> = {
  text: "text", email: "email", phone: "tel", url: "url", number: "number", date: "date",
};

const AUTOCOMPLETE: Record<string, string> = {
  full_name: "name", email: "email", phone: "tel", current_location: "address-level2",
  current_company: "organization", current_designation: "organization-title", linkedin_url: "url",
};

export default function ApplicationFormFields({
  fields, answers, onChange, resume, onResume, errors, accept = ".pdf,.doc,.docx", disabled = false,
}: Props) {
  return (
    <>
      {fields.map(f => {
        const id = `apf-${f.key}`;
        const err = errors[f.key];
        const describedBy = [f.help_text ? `${id}-help` : "", err ? `${id}-err` : ""].filter(Boolean).join(" ") || undefined;
        const label = (
          <label className="field-label" htmlFor={id}>
            {f.label}{f.required && <span style={{ color: "var(--error)" }}> *</span>}
          </label>
        );
        const help = f.help_text ? (
          <div id={`${id}-help`} className="text-xs" style={{ color: "var(--on-variant)" }}>{f.help_text}</div>
        ) : null;
        const errorMsg = err ? <div id={`${id}-err`} className="field-error-msg" role="alert">{err}</div> : null;
        const value = answers[f.key];

        if (f.type === "checkbox") {
          return (
            <div key={f.key} className="field-group" style={{ marginBottom: 14 }}>
              <label htmlFor={id} style={{ display: "flex", gap: 8, alignItems: "flex-start", cursor: "pointer" }}>
                <input id={id} type="checkbox" checked={value === true} disabled={disabled}
                  aria-invalid={!!err} aria-describedby={describedBy}
                  onChange={e => onChange(f.key, e.target.checked)} style={{ marginTop: 3 }} />
                <span>{f.label}{f.required && <span style={{ color: "var(--error)" }}> *</span>}</span>
              </label>
              {help}{errorMsg}
            </div>
          );
        }

        if (f.type === "multiselect") {
          const chosen = Array.isArray(value) ? value : [];
          const toggle = (option: string, on: boolean) =>
            onChange(f.key, f.options.filter(o => (o === option ? on : chosen.includes(o))));
          return (
            <fieldset key={f.key} className="field-group" style={{ marginBottom: 14, border: 0, padding: 0 }}
              aria-invalid={!!err} aria-describedby={describedBy}>
              <legend className="field-label">
                {f.label}{f.required && <span style={{ color: "var(--error)" }}> *</span>}
              </legend>
              <div style={{ display: "flex", flexWrap: "wrap", gap: "6px 16px" }}>
                {f.options.map((o, n) => (
                  <label key={o} htmlFor={`${id}-${n}`} style={{ display: "flex", gap: 6, alignItems: "center", cursor: "pointer" }}>
                    <input id={`${id}-${n}`} type="checkbox" checked={chosen.includes(o)} disabled={disabled}
                      onChange={e => toggle(o, e.target.checked)} />
                    <span>{o}</span>
                  </label>
                ))}
              </div>
              {help}{errorMsg}
            </fieldset>
          );
        }

        let control;
        if (f.type === "file") {
          control = (
            <>
              <input id={id} type="file" accept={accept} disabled={disabled} className="field-input"
                aria-invalid={!!err} aria-describedby={describedBy}
                onChange={e => onResume(e.target.files?.[0] ?? null)} />
              {resume && (
                <div className="text-xs" style={{ color: "var(--on-variant)" }}>
                  <i className="ti ti-file" /> {resume.name} ({Math.max(1, Math.round(resume.size / 1024))} KB)
                </div>
              )}
            </>
          );
        } else if (f.type === "textarea") {
          control = (
            <textarea id={id} className="field-input" rows={4} disabled={disabled}
              maxLength={f.max_length ?? undefined} value={typeof value === "string" ? value : ""}
              aria-invalid={!!err} aria-describedby={describedBy}
              onChange={e => onChange(f.key, e.target.value)} />
          );
        } else if (f.type === "dropdown") {
          control = (
            <select id={id} className="field-input field-select" disabled={disabled}
              value={typeof value === "string" ? value : ""}
              aria-invalid={!!err} aria-describedby={describedBy}
              onChange={e => onChange(f.key, e.target.value)}>
              <option value="">Select…</option>
              {f.options.map(o => <option key={o} value={o}>{o}</option>)}
            </select>
          );
        } else {
          control = (
            <input id={id} className="field-input" type={INPUT_TYPES[f.type] ?? "text"} disabled={disabled}
              inputMode={f.type === "phone" ? "tel" : f.type === "number" ? "decimal" : undefined}
              autoComplete={AUTOCOMPLETE[f.key]}
              maxLength={f.max_length ?? undefined}
              min={f.type === "number" && f.min !== null ? f.min : undefined}
              max={f.type === "number" && f.max !== null ? f.max : undefined}
              value={typeof value === "string" ? value : ""}
              aria-invalid={!!err} aria-describedby={describedBy}
              onChange={e => onChange(f.key, e.target.value)} />
          );
        }
        return (
          <div key={f.key} className="field-group" style={{ marginBottom: 14 }}>
            {label}{control}{help}{errorMsg}
          </div>
        );
      })}
    </>
  );
}
