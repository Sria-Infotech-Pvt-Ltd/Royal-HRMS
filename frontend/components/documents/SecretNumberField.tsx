"use client";

// An identity or account number. The one on file is shown hidden and read-only; "Show" fetches it (which is written to the audit log)
// and "Change" opens an empty box. A new number replaces the one on file only when it is complete, so a half-typed number or the
// hidden text itself can never overwrite a real one.

import { useState, type ReactNode } from "react";
import FieldError from "@/components/shared/FieldError";
import { useT } from "@/hooks/useI18n";
import { isHiddenNumber } from "@/lib/documentReading";
import DocumentLockNote, { type DocumentLock } from "./DocumentLockNote";
import "./documentReading.css";

export interface NumberRule { clean: (raw: string) => string; isComplete: (value: string) => boolean; maxLength: number; placeholder?: string }

interface Props {
  label: string;
  value: string;
  onChange: (value: string) => void;
  rule: NumberRule;
  /** The hidden form of the number on file, for a form whose own value is empty until somebody types (Edit full record). */
  onFile?: string;
  isRequired?: boolean;
  error?: string;
  /** Left out when the signed-in person may not see full numbers. */
  onReveal?: () => Promise<string>;
  lock?: DocumentLock;
  children?: ReactNode;
}

export default function SecretNumberField({ label, value, onChange, rule, onFile, isRequired = false, error, onReveal, lock, children }: Props) {
  const t = useT();
  /** What the box held when "Change" was pressed, what is typed since, and the last complete number typed. */
  const [change, setChange] = useState<{ before: string; typed: string; complete: string } | null>(null);
  const [revealed, setRevealed] = useState<string | null>(null);
  const [revealError, setRevealError] = useState("");
  const isHidden = isHiddenNumber(value);
  const hiddenText = isHidden ? value : value === "" ? onFile ?? "" : "";
  const isShowingStored = hiddenText !== "" && change === null;

  // A hire draft is saved while typing, so its old number is gone once a complete new one was typed. The edit form saves at the end.
  const canKeepOld = change !== null && (onFile !== undefined || change.complete === "");

  const startChange = () => { setRevealed(null); setChange({ before: value, typed: "", complete: "" }); };
  function type(raw: string) {
    const typed = rule.clean(raw);
    if (!change) { onChange(typed); return; }
    const complete = rule.isComplete(typed) ? typed : change.complete;
    setChange({ ...change, typed, complete });
    onChange(rule.isComplete(typed) ? typed : canKeepOld ? change.before : complete);
  }
  async function reveal() {
    if (!onReveal) return;
    setRevealError("");
    try {
      setRevealed(await onReveal());
    } catch {
      setRevealError(t("Could not show this number. Please try again."));
    }
  }

  return (
    <>
      <label>{label} {isRequired && <span className="req">*</span>}</label>
      {isShowingStored ? (
        <div className="docread-number">
          <input className="finput" readOnly value={revealed ?? hiddenText} aria-label={label} autoComplete="off" />
          {onReveal && (
            <button type="button" className="docread-icon" onClick={() => (revealed === null ? reveal() : setRevealed(null))}
              aria-label={revealed === null ? t("Show {field}", { field: label }) : t("Hide {field}", { field: label })} title={revealed === null ? t("Show (recorded in the audit log)") : t("Hide")}>
              <i className={`ti ${revealed === null ? "ti-eye" : "ti-eye-off"}`} aria-hidden="true" />
            </button>
          )}
          {!lock && <button type="button" className="hw-link" onClick={startChange}>{t("Change")}</button>}
        </div>
      ) : (
        <input className="finput" value={change ? change.typed : value} onChange={event => type(event.target.value)} placeholder={rule.placeholder}
          maxLength={rule.maxLength} aria-label={label} autoComplete="off" autoFocus={change !== null} />
      )}
      <FieldError message={error || revealError || null} />
      <DocumentLockNote lock={isShowingStored && lock ? { ...lock, onReason: reason => { lock.onReason(reason); startChange(); } } : undefined} />
      {change && (
        <div className="hint">
          {!rule.isComplete(change.typed) && t("Until the new number is complete, the number on file is kept.")}{" "}
          {canKeepOld && <button type="button" className="hw-link" onClick={() => { onChange(change.before); setChange(null); }}>{t("Keep the number on file")}</button>}
        </div>
      )}
      {children}
    </>
  );
}
