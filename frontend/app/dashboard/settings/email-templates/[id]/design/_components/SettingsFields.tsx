"use client"

import { useT } from "@/hooks/useI18n"
import type { LayoutSettings } from "@/types/emailLayout"
import { ChoiceField, ColourField, NumberField } from "@/components/builder/fields"

interface Props {
  settings: LayoutSettings
  onChange: (patch: Partial<LayoutSettings>) => void
}

/** Whole-email settings: width, font, corners, colours, and the colours used in dark mode. */
export default function SettingsFields({ settings, onChange }: Props) {
  const t = useT()
  return (
    <>
      <NumberField label={t("Email width")} value={settings.width} min={480} max={700} onChange={width => onChange({ width })} />
      <ChoiceField label={t("Font")} value={settings.font} onChange={font => onChange({ font })}
        choices={[{ id: "sans", label: t("Modern") }, { id: "serif", label: t("Classic") }, { id: "mono", label: t("Typewriter") }]} />
      <NumberField label={t("Rounded corners")} value={settings.radius} min={0} max={32} onChange={radius => onChange({ radius })} />
      <ColourField label={t("Accent colour")} value={settings.accent} onChange={accent => onChange({ accent })} />
      <ColourField label={t("Page background")} value={settings.page_bg} onChange={page_bg => onChange({ page_bg })} />
      <ColourField label={t("Email background")} value={settings.content_bg} onChange={content_bg => onChange({ content_bg })} />
      <ColourField label={t("Text colour")} value={settings.text_color} onChange={text_color => onChange({ text_color })} />
      <div className="field-label" style={{ marginTop: 14 }}>{t("Dark mode colours")}</div>
      <ColourField label={t("Page background")} value={settings.dark_page_bg} onChange={dark_page_bg => onChange({ dark_page_bg })} />
      <ColourField label={t("Email background")} value={settings.dark_content_bg} onChange={dark_content_bg => onChange({ dark_content_bg })} />
      <ColourField label={t("Text colour")} value={settings.dark_text_color} onChange={dark_text_color => onChange({ dark_text_color })} />
    </>
  )
}
