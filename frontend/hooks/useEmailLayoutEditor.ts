import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import clientApi from "@/lib/clientApi"
import { API } from "@/lib/api/endpoints"
import { useFetch } from "@/hooks/useFetch"
import { newBlock, newBlockId } from "@/lib/emailLayoutBlocks"
import type { BlockProps, BlockType, LayoutDesign, LayoutOutcome, LayoutPayload, LayoutSettings } from "@/types/emailLayout"

const HISTORY_LIMIT = 50
const TYPING_MERGE_MS = 800
export const SETTINGS_ID = "settings"

function messageFrom(error: unknown, fallback: string): string {
  return (error as { response?: { data?: { message?: string } } })?.response?.data?.message ?? fallback
}

/**
 * The email builder's state for one template: the design being edited, which block is selected, undo and redo, and saving. Changes stay
 * on screen until Save; typing in one field is merged into one undo step.
 */
export function useEmailLayoutEditor(templateId: number) {
  const loaded = useFetch<LayoutPayload>(API.settings.emailTemplateLayout(templateId))
  const [design, setDesign] = useState<LayoutDesign | null>(null)
  const [isActive, setActive] = useState(false)
  const [selectedId, setSelectedId] = useState<string>(SETTINGS_ID)
  const [past, setPast] = useState<LayoutDesign[]>([])
  const [future, setFuture] = useState<LayoutDesign[]>([])
  const [isDirty, setDirty] = useState(false)
  const [isBusy, setBusy] = useState(false)
  const lastEdit = useRef<{ key: string; at: number }>({ key: "", at: 0 })

  useEffect(() => {
    if (!loaded.data) return
    setDesign(loaded.data.data)
    setActive(loaded.data.has_layout ? loaded.data.is_active : true)
    setPast([]); setFuture([]); setDirty(!loaded.data.has_layout)
  }, [loaded.data])

  const commit = useCallback((next: LayoutDesign, mergeKey = "") => {
    setDesign(current => {
      if (current) {
        const isTyping = mergeKey !== "" && lastEdit.current.key === mergeKey && Date.now() - lastEdit.current.at < TYPING_MERGE_MS
        if (!isTyping) setPast(history => [...history.slice(-(HISTORY_LIMIT - 1)), current])
      }
      return next
    })
    lastEdit.current = { key: mergeKey, at: Date.now() }
    setFuture([]); setDirty(true)
  }, [])

  const edit = useCallback((change: (current: LayoutDesign) => LayoutDesign, mergeKey = "") => {
    if (design) commit(change(design), mergeKey)
  }, [design, commit])

  const addBlock = useCallback((type: BlockType, index?: number) => {
    const block = newBlock(type)
    edit(current => {
      const blocks = [...current.blocks]
      blocks.splice(index ?? blocks.length, 0, block)
      return { ...current, blocks }
    })
    setSelectedId(block.id)
  }, [edit])

  const moveBlock = useCallback((from: number, to: number) => edit(current => {
    if (to < 0 || to >= current.blocks.length || from === to) return current
    const blocks = [...current.blocks]
    const [moved] = blocks.splice(from, 1)
    blocks.splice(to, 0, moved)
    return { ...current, blocks }
  }), [edit])

  const duplicateBlock = useCallback((id: string) => edit(current => {
    const index = current.blocks.findIndex(block => block.id === id)
    if (index < 0) return current
    const copy = { ...current.blocks[index], id: newBlockId(), props: structuredClone(current.blocks[index].props) }
    const blocks = [...current.blocks]
    blocks.splice(index + 1, 0, copy)
    setSelectedId(copy.id)
    return { ...current, blocks }
  }), [edit])

  const removeBlock = useCallback((id: string) => {
    edit(current => ({ ...current, blocks: current.blocks.filter(block => block.id !== id) }))
    setSelectedId(SETTINGS_ID)
  }, [edit])

  const updateProps = useCallback((id: string, patch: BlockProps) => edit(current => ({
    ...current, blocks: current.blocks.map(block => block.id === id ? { ...block, props: { ...block.props, ...patch } } : block),
  }), `${id}:${Object.keys(patch).join(",")}`), [edit])

  const updateSettings = useCallback((patch: Partial<LayoutSettings>) => edit(current => ({
    ...current, settings: { ...current.settings, ...patch },
  }), `settings:${Object.keys(patch).join(",")}`), [edit])

  const undo = useCallback(() => {
    if (!design || past.length === 0) return
    setFuture(items => [design, ...items]); setDesign(past[past.length - 1]); setPast(past.slice(0, -1)); setDirty(true)
  }, [design, past])

  const redo = useCallback(() => {
    if (!design || future.length === 0) return
    setPast(items => [...items, design]); setDesign(future[0]); setFuture(future.slice(1)); setDirty(true)
  }, [design, future])

  const save = useCallback(async (note = ""): Promise<LayoutOutcome> => {
    if (!design) return { isOk: false, message: "Nothing to save yet." }
    setBusy(true)
    try {
      const response = await clientApi.put<{ message?: string }>(API.settings.emailTemplateLayout(templateId), { data: design, is_active: isActive, note })
      setDirty(false)
      loaded.refetch()
      return { isOk: true, message: response.data.message ?? "" }
    } catch (error) {
      return { isOk: false, message: messageFrom(error, "Could not save the design.") }
    } finally {
      setBusy(false)
    }
  }, [design, isActive, templateId, loaded])

  const selectedBlock = useMemo(() => design?.blocks.find(block => block.id === selectedId) ?? null, [design, selectedId])

  return {
    payload: loaded.data, isLoading: loaded.loading, loadError: loaded.error, design, isActive, selectedId, selectedBlock, isDirty, isBusy,
    canUndo: past.length > 0, canRedo: future.length > 0,
    setSelectedId, setActive: (value: boolean) => { setActive(value); setDirty(true) },
    addBlock, moveBlock, duplicateBlock, removeBlock, updateProps, updateSettings, undo, redo, save,
  }
}
