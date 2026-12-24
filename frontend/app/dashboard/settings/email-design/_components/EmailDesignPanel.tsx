"use client"

import LoadingState from "@/components/LoadingState"
import { useToast } from "@/components/ToastProvider"
import { useT } from "@/hooks/useI18n"
import { useEmailDesign, type DesignOutcome } from "@/hooks/useEmailDesign"
import EmailDesignForm from "./EmailDesignForm"
import EmailDesignLibrary from "./EmailDesignLibrary"
import EmailDesignPictures from "./EmailDesignPictures"
import EmailDesignPreview from "./EmailDesignPreview"

/** The Email Design editor (colours, title band, footer note) with its live preview. Shown as a tab of Settings > Email Templates. */
export default function EmailDesignPanel() {
  const t = useT()
  const { showToast } = useToast()
  const design = useEmailDesign()

  async function announce(action: () => Promise<DesignOutcome>) {
    const outcome = await action()
    showToast(outcome.message, outcome.isOk ? "success" : "error")
  }

  return (
    <>
      <div className="page-sub" style={{ marginBottom: 14 }}>{t("Choose how every outgoing email looks. Your company logo, name and address are added automatically.")}</div>
      <EmailDesignLibrary onDefaultChanged={design.reload} />
      {design.isLoading && <LoadingState label={t("Loading the email design…")} fullHeight />}
      {!design.isLoading && design.loadError && <div className="field-error-msg" role="alert">{design.loadError}</div>}
      {!design.isLoading && !design.loadError && (
        <EmailDesignPictures bannerUrl={design.bannerUrl} footerUrl={design.footerUrl} isBusy={design.isBusy} onRemove={slot => announce(() => design.removePicture(slot))} />
      )}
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
