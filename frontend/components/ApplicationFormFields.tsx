"use client";

// Renders an application form's fields. Used by the public /apply page and by
// the HR preview, so HR sees exactly what candidates see.

import { useEffect, useRef, useState } from "react";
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

/** A dropdown whose list lets the candidate tick several options. Choices stay in the form's order. */
function MultiSelectDropdown({ id, options, value, onChange, disabled, invalid, describedBy }: {
  id: string; options: string[]; value: string[]; onChange: (chosen: string[]) => void;
  disabled: boolean; invalid: boolean; describedBy?: string;
}) {
  const [open, setOpen] = useState(false);
  const boxRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointer = (e: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const toggle = (option: string, on: boolean) =>
    onChange(options.filter(o => (o === option ? on : value.includes(o))));

  return (
    <div ref={boxRef} style={{ position: "relative" }}>
      <button id={id} type="button" className={`field-input field-select${invalid ? " field-error" : ""}`} disabled={disabled}
        aria-expanded={open} aria-controls={`${id}-list`} aria-describedby={describedBy}
        onClick={() => setOpen(o => !o)}
        style={{ textAlign: "left", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", cursor: "pointer" }}>
        {value.length ? value.join(", ") : <span style={{ color: "var(--on-variant)" }}>Select…</span>}
      </button>
      {open && (
        <div id={`${id}-list`} role="group" aria-label="Options"
          style={{
            position: "absolute", zIndex: 30, top: "calc(100% + 4px)", left: 0, right: 0, maxHeight: 240,
            overflowY: "auto", background: "var(--surface)", border: "1px solid var(--outline-v)",
            borderRadius: 8, boxShadow: "var(--shadow-md)", padding: 4,
          }}>
          {options.map((o, n) => (
            <label key={o} htmlFor={`${id}-${n}`}
              style={{ display: "flex", gap: 8, alignItems: "center", padding: "7px 10px", cursor: "pointer", borderRadius: 6 }}>
              <input id={`${id}-${n}`} type="checkbox" checked={value.includes(o)} onChange={e => toggle(o, e.target.checked)} />
              <span>{o}</span>
            </label>
          ))}
        </div>
      )}
    </div>
  );
}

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
        } else if (f.type === "multiselect") {
          control = (
            <MultiSelectDropdown id={id} options={f.options} value={Array.isArray(value) ? value : []}
              disabled={disabled} invalid={!!err} describedBy={describedBy}
              onChange={chosen => onChange(f.key, chosen)} />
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
