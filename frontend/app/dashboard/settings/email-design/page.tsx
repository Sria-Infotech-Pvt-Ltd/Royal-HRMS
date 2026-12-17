"use client"

import { useRouter } from "next/navigation"
import LoadingState from "@/components/LoadingState"
import { useToast } from "@/components/ToastProvider"
import { useT } from "@/hooks/useI18n"
import { useEmailDesign, type DesignOutcome } from "@/hooks/useEmailDesign"
import EmailDesignForm from "./_components/EmailDesignForm"
import EmailDesignPreview from "./_components/EmailDesignPreview"

export default function EmailDesignPage() {
  const t = useT()
  const router = useRouter()
  const { showToast } = useToast()
  const design = useEmailDesign()

  async function announce(action: () => Promise<DesignOutcome>) {
    const outcome = await action()
    showToast(outcome.message, outcome.isOk ? "success" : "error")
  }

  return (
    <>
      <div className="page-header">
        <div>
          <div className="page-title">{t("Email Design")}</div>
          <div className="page-sub">{t("Choose how every outgoing email looks. Your company logo, name and address are added automatically.")}</div>
        </div>
        <div className="page-actions">
          <button className="btn btn-ghost" onClick={() => router.push("/dashboard/settings")}>
            <i className="ti ti-arrow-left" /> {t("Back")}
          </button>
        </div>
      </div>
      {design.isLoading && <LoadingState label={t("Loading the email design…")} fullHeight />}
      {!design.isLoading && design.loadError && <div className="field-error-msg" role="alert">{design.loadError}</div>}
      {!design.isLoading && !design.loadError && (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 340px), 1fr))", gap: 16, alignItems: "start" }}>
          <EmailDesignForm draft={design.draft} templateOptions={design.templateOptions} templateId={design.templateId} isBusy={design.isBusy}
            isChanged={design.isChanged} isValid={design.isValid} hasSavedDesign={design.hasSavedDesign} onChange={design.change}
            onTemplate={design.setTemplateId} onSave={() => announce(design.save)} onReset={() => announce(design.reset)} onSendTest={() => announce(design.sendTest)} />
          <EmailDesignPreview html={design.preview?.html ?? ""} subject={design.preview?.subject ?? ""} isLoading={design.isPreviewing} />
        </div>
      )}
    </>
  )
}
