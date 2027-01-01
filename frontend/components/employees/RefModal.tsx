"use client";

// The Employee Directory reference's dialog shell: a title with an italic accent word, a one-line subtitle,
// a scrolling body of stacked sections, and a footer with a status note on the left and the actions on the
// right. Used by "Perform an action", "Basic pay" and "Leave". Other dialogs keep the app's shared <Modal>.

import { useDialogFocus } from "@/hooks/useDialogFocus";
import { useT } from "@/hooks/useI18n";
import { useId, useRef, type ReactNode } from "react";

interface Props {
  /** Plain part of the title, e.g. "Basic". */
  title: string;
  /** Italic accent word, e.g. "pay". */
  accent: string;
  subtitle?: ReactNode;
  onClose: () => void;
  /** Disables close (X, backdrop, Esc) while something is saving. */
  closeDisabled?: boolean;
  children: ReactNode;
  /** Left side of the footer. */
  note?: ReactNode;
  /** Right side of the footer — buttons. */
  actions: ReactNode;
  /** Narrower than the standard 740px, for a short form. */
  maxWidth?: number;
}

export default function RefModal({ title, accent, subtitle, onClose, closeDisabled = false, children, note, actions, maxWidth }: Props) {
  const t = useT();
  const titleId = useId();
  const pressedOnBackdrop = useRef(false);

  const dialogRef = useRef<HTMLDivElement>(null);
  // Shared with <Modal>, so when this opens over "Edit full record" Esc closes only this one.
  useDialogFocus(dialogRef, closeDisabled ? null : onClose);

  return (
    <div
      className="ref-modal-back"
      onMouseDown={event => { pressedOnBackdrop.current = event.target === event.currentTarget; }}
      onClick={event => { if (pressedOnBackdrop.current && event.target === event.currentTarget && !closeDisabled) onClose(); }}
    >
      <div ref={dialogRef} tabIndex={-1} className="modal sm ref-modal" role="dialog" aria-modal="true" aria-labelledby={titleId} style={maxWidth ? { maxWidth } : undefined}>
        <div className="modal-head">
          <div>
            <h2 id={titleId}>{title} <em className="hl">{accent}</em></h2>
            {subtitle && <p>{subtitle}</p>}
          </div>
          <button className="xbtn" type="button" aria-label={t("Close")} onClick={onClose} disabled={closeDisabled}>
            <i className="ti ti-x" />
          </button>
        </div>
        <div className="modal-body">
          <div className="actform">{children}</div>
        </div>
        <div className="modal-foot">
          <div className="progwrap">{note}</div>
          <div className="footacts">{actions}</div>
        </div>
      </div>
    </div>
  );
}
