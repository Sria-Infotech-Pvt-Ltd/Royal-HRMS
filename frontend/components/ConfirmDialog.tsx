"use client";

import { useRef, useState, type ReactNode } from "react";
import Modal from "@/components/Modal";

export interface ConfirmOptions {
  title: string;
  /** What will happen, with the record's name. */
  message: ReactNode;
  confirmLabel: string;
  /** Red confirm button and warning icon (deletes / removals). */
  danger?: boolean;
  /** Runs on confirm; the dialog shows a loading state until it finishes, then closes. Report results
   *  (toasts) inside it. */
  action: () => Promise<unknown> | void;
}

/** In-app replacement for window.confirm(): `confirm({...})` opens the dialog, render `dialog` once.
 *  The confirm button runs `action` once (no duplicate requests); Cancel / Esc / × close it unless busy. */
export function useConfirmDialog(zIndex = 1100) {
  const [opts, setOpts] = useState<ConfirmOptions | null>(null);
  const [busy, setBusy] = useState(false);
  const running = useRef(false);

  async function run() {
    if (!opts || running.current) return;
    running.current = true;
    setBusy(true);
    try {
      await opts.action();
    } finally {
      running.current = false;
      setBusy(false);
      setOpts(null);
    }
  }

  const close = () => { if (!running.current) setOpts(null); };

  const dialog = opts ? (
    <Modal
      title={<span style={opts.danger ? { color: "var(--error)" } : undefined}>
        <i className={`ti ${opts.danger ? "ti-alert-triangle" : "ti-help-circle"}`} style={{ marginRight: 6 }} />
        {opts.title}
      </span>}
      onClose={close} closeDisabled={busy} maxWidth="min(460px, 94vw)" zIndex={zIndex}
      footer={<>
        <button className="btn btn-ghost" onClick={close} disabled={busy}>Cancel</button>
        <button className={`btn ${opts.danger ? "btn-danger" : "btn-filled"}`} onClick={run} disabled={busy}>
          {busy ? <><i className="ti ti-loader-2" style={{ animation: "spin 1s linear infinite" }} /> Working…</>
                : <>{opts.danger && <i className="ti ti-trash" />} {opts.confirmLabel}</>}
        </button>
      </>}>
      <div style={{ fontSize: 14, lineHeight: 1.6, color: "var(--on-bg)" }}>{opts.message}</div>
    </Modal>
  ) : null;

  return { confirm: (o: ConfirmOptions) => setOpts(o), dialog, busy };
}
