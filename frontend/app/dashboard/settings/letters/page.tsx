"use client"

import { useRouter } from "next/navigation"
import { useT } from "@/hooks/useI18n"
import { useUrlTab } from "@/hooks/useUrlTab"
import LetterList from "./_components/LetterList"
import PageDesignsPanel from "./_components/PageDesignsPanel"

type Tab = "letters" | "designs"

const TABS: Tab[] = ["letters", "designs"]

export default function LettersSettingsPage() {
  const t = useT()
  const router = useRouter()
  const [tab, setTab] = useUrlTab<Tab>(TABS, "letters")
  return (
    <div style={{ padding: 16 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 14 }}>
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => router.push("/dashboard/settings")}><i className="ti ti-arrow-left" /> {t("Back")}</button>
        <h1 style={{ fontSize: 20, margin: 0 }}>{t("Letters (PDF)")}</h1>
      </div>
      <div role="tablist" style={{ display: "flex", gap: 6, marginBottom: 14 }}>
        {TABS.map(id => (
          <button key={id} type="button" role="tab" aria-selected={tab === id} className={tab === id ? "btn btn-filled btn-sm" : "btn btn-ghost btn-sm"} onClick={() => setTab(id)}>
            {id === "letters" ? t("Letters") : t("Page designs")}
          </button>
        ))}
      </div>
      {tab === "letters" ? <LetterList /> : <PageDesignsPanel />}
    </div>
  )
}
