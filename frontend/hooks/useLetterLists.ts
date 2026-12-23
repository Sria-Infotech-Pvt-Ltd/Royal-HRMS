import { useCallback } from "react"
import clientApi from "@/lib/clientApi"
import { API } from "@/lib/api/endpoints"
import { useFetch } from "@/hooks/useFetch"
import type { LetterDetail, LetterListPayload, PageDesign } from "@/types/letter"

export interface ActionOutcome<T = undefined> {
  isOk: boolean
  message: string
  value?: T
}

function messageFrom(error: unknown, fallback: string): string {
  return (error as { response?: { data?: { message?: string } } })?.response?.data?.message ?? fallback
}

/** The letters list and what can be done to a letter from it: create, copy, switch on or off. */
export function useLetterList(kind: "letter" | "certificate" = "letter") {
  const list = useFetch<LetterListPayload>(`${API.settings.letterTemplates}?page_size=100${kind === "certificate" ? "&kind=certificate" : ""}`)

  const run = useCallback(async <T,>(request: () => Promise<{ data: { data: T } }>, fallback: string): Promise<ActionOutcome<T>> => {
    try {
      const response = await request()
      list.refetch()
      return { isOk: true, message: "", value: response.data.data }
    } catch (error) {
      return { isOk: false, message: messageFrom(error, fallback) }
    }
  }, [list])

  return {
    letters: list.data?.results ?? [], isLoading: list.loading, error: list.error,
    create: (name: string, letterType: string) => run<LetterDetail>(() => clientApi.post(API.settings.letterTemplates, { name, letter_type: letterType }), "Could not create the letter."),
    duplicate: (id: string) => run<LetterDetail>(() => clientApi.post(API.settings.letterDuplicate(id)), "Could not copy the letter."),
    archive: (id: string) => run<unknown>(() => clientApi.delete(API.settings.letterTemplate(id)), "Could not archive the letter."),
    activate: (id: string) => run<unknown>(() => clientApi.put(API.settings.letterTemplate(id), { is_active: true }), "Could not switch the letter on."),
  }
}

/** The page designs and their changes (settings, images). */
export function usePageDesigns(layout: "letter" | "certificate" = "letter") {
  const list = useFetch<PageDesign[]>(layout === "certificate" ? `${API.settings.letterPageDesigns}?layout=certificate` : API.settings.letterPageDesigns)

  const run = useCallback(async (request: () => Promise<unknown>, fallback: string): Promise<ActionOutcome> => {
    try {
      await request()
      list.refetch()
      return { isOk: true, message: "" }
    } catch (error) {
      return { isOk: false, message: messageFrom(error, fallback) }
    }
  }, [list])

  return {
    designs: list.data ?? [], isLoading: list.loading, error: list.error, reload: list.refetch,
    create: () => run(() => clientApi.post(API.settings.letterPageDesigns, { layout }), "Could not create the page design."),
    save: (design: PageDesign) => run(() => clientApi.put(API.settings.letterPageDesign(design.id), design), "Could not save the page design."),
    remove: (id: string) => run(() => clientApi.delete(API.settings.letterPageDesign(id)), "Could not delete the page design."),
    useForAll: (id: string) => run(() => clientApi.post(API.settings.letterPageDesignUseForAll(id), {}), "Could not apply the page design to all letters."),
    uploadImage: (id: string, slot: "banner" | "footer" | "background", file: File) => {
      const form = new FormData()
      form.append("slot", slot); form.append("file", file)
      return run(() => clientApi.post(API.settings.letterPageDesignImage(id), form), "Could not upload the image.")
    },
    removeImage: (id: string, slot: "banner" | "footer" | "background") => run(() => clientApi.delete(`${API.settings.letterPageDesignImage(id)}?slot=${slot}`), "Could not remove the image."),
  }
}
