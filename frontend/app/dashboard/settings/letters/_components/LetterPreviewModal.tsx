"use client"

import Modal from "@/components/Modal"
import { useT } from "@/hooks/useI18n"
import { useLetterPdfPreview } from "@/hooks/useLetterPdfPreview"

interface Props {
  title: string
  /** The letter to draw. For a page design preview this is any active letter, drawn on that design. */
  letterId: string
  pageDesignId?: string
  onClose: () => void
}

/** A full-size look at a letter as it will print, with made-up values. Nothing is sent or saved. */
export default function LetterPreviewModal({ title, letterId, pageDesignId, onClose }: Props) {
  const t = useT()
  const { url, error, isLoading } = useLetterPdfPreview(letterId, pageDesignId)
  const fileName = `${title.replace(/[^\w\- ]+/g, "").trim() || "letter"}.pdf`

  const footer = (
    <>
      <span style={{ marginRight: "auto", fontSize: 12, color: "var(--on-variant)" }}>{t("Sample values are shown. Nothing is sent.")}</span>
      {url && <a className="btn btn-outline" href={url} download={fileName}><i className="ti ti-download" /> {t("Download")}</a>}
      {url && <a className="btn btn-outline" href={url} target="_blank" rel="noreferrer"><i className="ti ti-external-link" /> {t("Open in new tab")}</a>}
      <button type="button" className="btn btn-filled" onClick={onClose}>{t("Close")}</button>
    </>
  )

  return (
    <Modal title={<><i className="ti ti-eye" /> {title}</>} onClose={onClose} size="lg" maxWidth={920} scrollBody footer={footer} bodyStyle={{ padding: 0, background: "var(--bg-low)" }}>
      <div style={{ height: "72vh", minHeight: 420, display: "flex", alignItems: "center", justifyContent: "center" }}>
        {isLoading && <div style={{ color: "var(--on-variant)" }}><i className="ti ti-loader-2 spin" /> {t("Drawing the letter…")}</div>}
        {error && <div role="alert" style={{ color: "var(--error)", padding: 24, textAlign: "center" }}>{t(error)}</div>}
        {url && <iframe src={url} title={title} style={{ width: "100%", height: "100%", border: 0, background: "#fff" }} />}
      </div>
    </Modal>
  )
}
