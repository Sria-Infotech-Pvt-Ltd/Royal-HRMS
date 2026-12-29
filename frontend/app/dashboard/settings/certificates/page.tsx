"use client"

import { useRouter } from "next/navigation"
import { useT } from "@/hooks/useI18n"
import { useUrlTab } from "@/hooks/useUrlTab"
import LetterList from "../letters/_components/LetterList"
import PageDesignsPanel from "../letters/_components/PageDesignsPanel"

type Tab = "certificates" | "designs"

const TABS: Tab[] = ["certificates", "designs"]

/** Settings -> Certificates: the certificates themselves and their own designs, kept apart from the PDF letters and the email designs. */
export default function CertificatesSettingsPage() {
  const t = useT()
  const router = useRouter()
  const [tab, setTab] = useUrlTab<Tab>(TABS, "certificates")
  return (
    <div style={{ padding: 16 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 14 }}>
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => router.push("/dashboard/settings")}><i className="ti ti-arrow-left" /> {t("Back")}</button>
        <h1 style={{ fontSize: 20, margin: 0 }}>{t("Certificates")}</h1>
      </div>
      <div role="tablist" style={{ display: "flex", gap: 6, marginBottom: 14 }}>
        {TABS.map(id => (
          <button key={id} type="button" role="tab" aria-selected={tab === id} className={tab === id ? "btn btn-filled btn-sm" : "btn btn-ghost btn-sm"} onClick={() => setTab(id)}>
            {id === "certificates" ? t("Certificates") : t("Designs")}
          </button>
        ))}
      </div>
      {tab === "certificates" ? <LetterList kind="certificate" /> : <PageDesignsPanel layout="certificate" />}
    </div>
  )
}
