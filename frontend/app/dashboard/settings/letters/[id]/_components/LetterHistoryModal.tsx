"use client"

import { useState } from "react"
import Modal from "@/components/Modal"
import { useConfirm } from "@/components/DialogProvider"
import { useToast } from "@/components/ToastProvider"
import { useT } from "@/hooks/useI18n"
import { useLetterVersions } from "@/hooks/useLetterVersions"
import type { IssueOutcome } from "@/types/letter"

interface Props {
  letterId: string
  hasUnsavedChanges: boolean
  onRestored: () => void
  onClose: () => void
}

/** Every saved version of the letter, newest first. Open one as a PDF to look at it, or restore it (it becomes a new version; nothing is lost). */
export default function LetterHistoryModal({ letterId, hasUnsavedChanges, onRestored, onClose }: Props) {
  const t = useT()
  const confirm = useConfirm()
  const { showToast } = useToast()
  const versions = useLetterVersions(letterId)
  const [isBusy, setBusy] = useState(false)

  async function run(action: () => Promise<IssueOutcome>, done = "") {
    setBusy(true)
    try {
      const outcome = await action()
      showToast(outcome.isOk ? done : outcome.message, outcome.isOk ? "success" : "error")
      return outcome.isOk
    } finally {
      setBusy(false)
    }
  }

  async function restore(number: number) {
    const question = hasUnsavedChanges
      ? t("You have unsaved changes in the editor. Restoring replaces them. Restore this version?")
      : t("Restore this version? It becomes the newest version; the others are kept.")
    if (!(await confirm(question))) return
    if (await run(() => versions.restore(number), t("Version restored."))) { onRestored(); onClose() }
  }

  return (
    <Modal title={t("Version history")} onClose={onClose} closeDisabled={isBusy} scrollBody footer={<button className="btn btn-ghost" onClick={onClose}>{t("Close")}</button>}>
      {versions.isLoading && <div>{t("Loading…")}</div>}
      {versions.error && <div role="alert" style={{ color: "var(--error)" }}>{versions.error}</div>}
      {versions.payload?.versions.map(row => {
        const isCurrent = row.number === versions.payload?.current
        return (
          <div key={row.number} style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: 8, padding: "8px 0", borderTop: "1px solid var(--outline-v)", fontSize: 13 }}>
            <span style={{ minWidth: 0 }}>
              <strong>{t("Version")} {row.number}</strong>{isCurrent ? ` · ${t("Current")}` : ""}
              <span style={{ display: "block", color: "var(--on-variant)" }}>
                {new Date(row.created_at).toLocaleString()}{row.created_by ? ` · ${row.created_by}` : ""}{row.note ? ` · ${row.note}` : ""}
              </span>
            </span>
            <span style={{ display: "flex", gap: 6 }}>
              <button className="btn btn-ghost btn-sm" disabled={isBusy} onClick={() => run(() => versions.view(row.number))}><i className="ti ti-eye" /> {t("View PDF")}</button>
              {!isCurrent && <button className="btn btn-ghost btn-sm" disabled={isBusy} onClick={() => restore(row.number)}><i className="ti ti-restore" /> {t("Restore")}</button>}
            </span>
          </div>
        )
      })}
    </Modal>
  )
}
