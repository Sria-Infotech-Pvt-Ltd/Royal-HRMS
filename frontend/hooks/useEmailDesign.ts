import { tr } from "@/lib/i18n/tr"
import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import clientApi from "@/lib/clientApi"
import { API } from "@/lib/api/endpoints"
import { useFetch } from "@/hooks/useFetch"
import type { EmailDesign, EmailDesignDraft, EmailDesignPreviewResult } from "@/types/emailDesign"

const PREVIEW_DELAY_MS = 300
const HEX_COLOR = /^#[0-9a-fA-F]{6}$/
export const FOOTER_NOTE_MAX = 300
export const BUILT_IN_DESIGN: EmailDesignDraft = {
  accent_color: "#4f46e5", hero_color: "#1e1b4b", show_title_band: true, footer_note: "",
  logo_position: "left", logo_size: "medium", header_style: "white", show_company_name: false, show_header_divider: false,
}

export interface TemplateOption { id: number; label: string }

export interface DesignOutcome { isOk: boolean; message: string }

function messageFrom(error: unknown, fallback: string): string {
  return (error as { response?: { data?: { message?: string } } })?.response?.data?.message ?? fallback
}

/** The templates list comes grouped by type (optionally inside `results`); flatten it into a plain list for the "preview with" picker. */
function listTemplateOptions(raw: unknown): TemplateOption[] {
  const holder = raw as { results?: unknown } | null
  const grouped = holder && typeof holder === "object" && holder.results && typeof holder.results === "object" ? holder.results : raw
  if (!grouped || typeof grouped !== "object") return []
  return Object.values(grouped as Record<string, unknown>).flatMap(group => (Array.isArray(group) ? group : []))
    .filter((row): row is { id: number; display_name: string; is_active: boolean } => typeof row?.id === "number")
    .filter(row => row.is_active !== false)
    .map(row => ({ id: row.id, label: row.display_name }))
    .sort((first, second) => first.label.localeCompare(second.label))
}

function toDraft(saved: EmailDesign): EmailDesignDraft {
  return {
    accent_color: saved.accent_color, hero_color: saved.hero_color, show_title_band: saved.show_title_band, footer_note: saved.footer_note,
    logo_position: saved.logo_position ?? BUILT_IN_DESIGN.logo_position, logo_size: saved.logo_size ?? BUILT_IN_DESIGN.logo_size,
    header_style: saved.header_style ?? BUILT_IN_DESIGN.header_style, show_company_name: saved.show_company_name ?? false,
    show_header_divider: saved.show_header_divider ?? false,
  }
}

/**
 * Settings > Email Design: the saved design, an editable draft of it, a live preview of the draft (optionally through a real template),
 * save, reset to the built-in look, and a test mail to the signed-in person. A slower, older preview never replaces a newer one.
 */
export function useEmailDesign() {
  const saved = useFetch<EmailDesign>(API.settings.emailDesign)
  const templates = useFetch<unknown>(API.settings.emailTemplates)
  const [draft, setDraft] = useState<EmailDesignDraft>(BUILT_IN_DESIGN)
  const [templateId, setTemplateId] = useState<number | null>(null)
  const [preview, setPreview] = useState<EmailDesignPreviewResult | null>(null)
  const [isPreviewing, setPreviewing] = useState(false)
  const [isBusy, setBusy] = useState(false)
  const latest = useRef(0)

  useEffect(() => { if (saved.data) setDraft(toDraft(saved.data)) }, [saved.data])

  const isValid = HEX_COLOR.test(draft.accent_color) && HEX_COLOR.test(draft.hero_color) && draft.footer_note.length <= FOOTER_NOTE_MAX
  const isChanged = useMemo(() => {
    const base = saved.data ? toDraft(saved.data) : BUILT_IN_DESIGN
    return (Object.keys(base) as (keyof EmailDesignDraft)[]).some(key => base[key] !== draft[key])
  }, [saved.data, draft])
  const templateOptions = useMemo(() => listTemplateOptions(templates.data), [templates.data])
  const body = useMemo(() => ({ ...draft, template_id: templateId }), [draft, templateId])

  useEffect(() => {
    if (!isValid || saved.loading) return
    const ticket = ++latest.current
    const timer = setTimeout(async () => {
      setPreviewing(true)
      try {
        const { data } = await clientApi.post<{ data: EmailDesignPreviewResult }>(API.settings.emailDesignPreview, body)
        if (ticket === latest.current) setPreview(data.data)
      } catch {
        if (ticket === latest.current) setPreview(null)
      } finally {
        if (ticket === latest.current) setPreviewing(false)
      }
    }, PREVIEW_DELAY_MS)
    return () => clearTimeout(timer)
  }, [body, isValid, saved.loading, saved.data])

  const change = useCallback((patch: Partial<EmailDesignDraft>) => setDraft(current => ({ ...current, ...patch })), [])

  const run = useCallback(async (job: () => Promise<string>, failure: string): Promise<DesignOutcome> => {
    setBusy(true)
    try { return { isOk: true, message: await job() } }
    catch (caught: unknown) { return { isOk: false, message: messageFrom(caught, failure) } }
    finally { setBusy(false) }
  }, [])

  const save = useCallback(() => run(async () => {
    await clientApi.put(API.settings.emailDesign, draft)
    saved.refetch()
    return tr("Email design saved. Every outgoing email now uses it.")
  }, tr("Could not save the email design.")), [run, draft, saved])

  const reset = useCallback(() => run(async () => {
    await clientApi.delete(API.settings.emailDesign)
    setDraft(BUILT_IN_DESIGN)
    saved.refetch()
    return tr("Email design reset to the built-in look.")
  }, tr("Could not reset the email design.")), [run, saved])

  const removePicture = useCallback((slot: "banner" | "footer") => run(async () => {
    await clientApi.delete(API.settings.emailDesignImage(slot))
    saved.refetch()
    return tr("Picture removed from the email design.")
  }, tr("Could not remove the picture.")), [run, saved])

  const sendTest = useCallback(() => run(async () => {
    const { data } = await clientApi.post<{ message: string }>(API.settings.emailDesignTestSend, body)
    return data.message
  }, tr("The test email could not be sent.")), [run, body])

  return { draft, change, isValid, isChanged, isLoading: saved.loading, loadError: saved.error, preview, isPreviewing, isBusy,
    templateId, setTemplateId, templateOptions, save, reset, sendTest, hasSavedDesign: !!saved.data?.updated_at,
    reload: saved.refetch, bannerUrl: saved.data?.banner_url ?? null, footerUrl: saved.data?.footer_url ?? null, removePicture }
}
