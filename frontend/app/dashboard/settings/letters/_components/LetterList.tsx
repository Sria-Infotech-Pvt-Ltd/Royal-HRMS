"use client"

import { useRouter } from "next/navigation"
import { useConfirm, usePromptDialog } from "@/components/DialogProvider"
import { useToast } from "@/components/ToastProvider"
import { useT } from "@/hooks/useI18n"
import { useState } from "react"
import { useLetterList } from "@/hooks/useLetterLists"
import type { ActionOutcome } from "@/hooks/useLetterLists"
import LetterPreviewModal from "./LetterPreviewModal"

interface Props { kind?: "letter" | "certificate" }

/** The letter templates (or, with kind="certificate", the certificates): open one to edit it, make a new one, copy, archive or bring back an archived one. */
export default function LetterList({ kind = "letter" }: Props) {
  const isCertificate = kind === "certificate"
  const t = useT()
  const router = useRouter()
  const confirm = useConfirm()
  const ask = usePromptDialog()
  const { showToast } = useToast()
  const list = useLetterList(kind)
  const [previewing, setPreviewing] = useState<{ id: string; name: string } | null>(null)

  const report = (outcome: ActionOutcome<unknown>, done: string) => showToast(outcome.isOk ? done : outcome.message, outcome.isOk ? "success" : "error")

  async function create() {
    const name = await ask({ title: isCertificate ? t("New certificate") : t("New letter"), inputLabel: isCertificate ? t("What is this certificate called?") : t("What is this letter called?"), confirmLabel: t("Create") })
    if (!name?.trim()) return
    const outcome = await list.create(name.trim(), isCertificate ? "certificate" : "custom")
    if (outcome.isOk && outcome.value) router.push(`/dashboard/settings/letters/${(outcome.value as { id: string }).id}`)
    else report(outcome, "")
  }

  async function archive(id: string) {
    if (await confirm(t("Archive this letter? It will no longer be sent, and you can switch it on again later."))) report(await list.archive(id), t("Letter archived."))
  }

  if (list.isLoading) return <div style={{ padding: 16 }}>{t("Loading…")}</div>
  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 12 }}>
        <div style={{ fontSize: 13, color: "var(--on-variant)" }}>{isCertificate ? t("Completion, achievement and other certificates, as landscape PDFs.") : t("Offer, appointment, relieving and any other letter, as PDFs.")}</div>
        <button type="button" className="btn btn-filled btn-sm" onClick={create}><i className="ti ti-plus" /> {isCertificate ? t("New certificate") : t("New letter")}</button>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(min(280px, 100%), 1fr))", gap: 12 }}>
        {list.letters.map(letter => (
          <div key={letter.id} className="card" style={{ padding: 14, opacity: letter.is_active ? 1 : 0.6 }}>
            <div style={{ fontWeight: 700 }}>{letter.name}</div>
            <div style={{ fontSize: 12, color: "var(--on-variant)", margin: "2px 0 10px" }}>
              {letter.letter_type_label} · {t("Version")} {letter.version}{letter.is_active ? "" : ` · ${t("Archived")}`}
            </div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              <button type="button" className="btn btn-outline btn-sm" aria-label={t("Preview {name}", { name: letter.name })} title={t("Preview")} onClick={() => setPreviewing({ id: letter.id, name: letter.name })}><i className="ti ti-eye" /> {t("Preview")}</button>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => router.push(`/dashboard/settings/letters/${letter.id}`)}><i className="ti ti-pencil" /> {t("Edit")}</button>
              <button type="button" className="btn btn-ghost btn-sm" onClick={async () => report(await list.duplicate(letter.id), t("Letter copied."))}><i className="ti ti-copy" /> {t("Duplicate")}</button>
              {letter.is_active
                ? <button type="button" className="btn btn-ghost btn-sm" onClick={() => archive(letter.id)}><i className="ti ti-archive" /> {t("Archive")}</button>
                : <button type="button" className="btn btn-ghost btn-sm" onClick={async () => report(await list.activate(letter.id), t("Letter switched on."))}><i className="ti ti-restore" /> {t("Switch on")}</button>}
            </div>
          </div>
        ))}
      </div>
      {previewing && <LetterPreviewModal title={previewing.name} letterId={previewing.id} onClose={() => setPreviewing(null)} />}
      {list.letters.length === 0 && <div style={{ padding: 16, color: "var(--on-variant)" }}>{isCertificate ? t("No certificates yet.") : t("No letters yet.")}</div>}
    </div>
  )
}
