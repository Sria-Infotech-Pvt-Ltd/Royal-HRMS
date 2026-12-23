"use client"

import { useT } from "@/hooks/useI18n"
import { cleanPersonName } from "@/lib/cleanPersonName"

interface NameSavedAsProps {
  /** The name parts as typed, joined in the order they are saved (e.g. first and last name). */
  parts: string[]
}

/** "Will be saved as: Durga Prasad" under the name fields, shown only when the standard format changes what was typed. */
export default function NameSavedAs({ parts }: NameSavedAsProps) {
  const t = useT()
  const typed = parts.join(" ").split(/\s+/).filter(Boolean).join(" ")
  const saved = cleanPersonName(typed)
  if (!typed || saved === typed) return null
  return <div style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 4 }}>{t("Will be saved as")}: <strong>{saved}</strong></div>
}
