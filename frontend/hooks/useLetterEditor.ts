import { useCallback, useEffect, useMemo, useState } from "react"
import clientApi from "@/lib/clientApi"
import { API } from "@/lib/api/endpoints"
import { useFetch } from "@/hooks/useFetch"
import { newLetterBlock, newLetterBlockId } from "@/lib/letterBlocks"
import type { LetterBlockType, LetterData, LetterDetail, LetterProps } from "@/types/letter"

function messageFrom(error: unknown, fallback: string): string {
  return (error as { response?: { data?: { message?: string } } })?.response?.data?.message ?? fallback
}

/** The letter editor's state for one letter: its blocks, which one is selected, the page design, active switch and saving. Changes stay on screen until Save. */
export function useLetterEditor(letterId: string) {
  const loaded = useFetch<LetterDetail>(API.settings.letterTemplate(letterId))
  const [data, setData] = useState<LetterData | null>(null)
  const [name, setName] = useState("")
  const [isActive, setActive] = useState(true)
  const [pageDesignId, setPageDesignId] = useState<string | null>(null)
  const [selectedId, setSelectedId] = useState("")
  const [isDirty, setDirty] = useState(false)
  const [isBusy, setBusy] = useState(false)

  useEffect(() => {
    if (!loaded.data) return
    setData(loaded.data.data); setName(loaded.data.name); setActive(loaded.data.is_active)
    setPageDesignId(loaded.data.page_design_id); setSelectedId(loaded.data.data.blocks[0]?.id ?? ""); setDirty(false)
  }, [loaded.data])

  const edit = useCallback((change: (current: LetterData) => LetterData) => {
    setData(current => (current ? change(current) : current)); setDirty(true)
  }, [])

  const addBlock = useCallback((type: LetterBlockType, index?: number) => {
    const block = newLetterBlock(type)
    edit(current => {
      const blocks = [...current.blocks]
      blocks.splice(index ?? blocks.length, 0, block)
      return { blocks }
    })
    setSelectedId(block.id)
  }, [edit])

  const moveBlock = useCallback((from: number, to: number) => edit(current => {
    if (to < 0 || to >= current.blocks.length || from === to) return current
    const blocks = [...current.blocks]
    const [moved] = blocks.splice(from, 1)
    blocks.splice(to, 0, moved)
    return { blocks }
  }), [edit])

  const duplicateBlock = useCallback((id: string) => edit(current => {
    const index = current.blocks.findIndex(block => block.id === id)
    if (index < 0) return current
    const copy = { ...current.blocks[index], id: newLetterBlockId(), props: structuredClone(current.blocks[index].props) }
    const blocks = [...current.blocks]
    blocks.splice(index + 1, 0, copy)
    setSelectedId(copy.id)
    return { blocks }
  }), [edit])

  const removeBlock = useCallback((id: string) => {
    edit(current => ({ blocks: current.blocks.filter(block => block.id !== id) }))
    setSelectedId("")
  }, [edit])

  const updateProps = useCallback((id: string, patch: LetterProps) => edit(current => ({
    blocks: current.blocks.map(block => (block.id === id ? { ...block, props: { ...block.props, ...patch } } : block)),
  })), [edit])

  const save = useCallback(async (note = ""): Promise<{ isOk: boolean; message: string }> => {
    if (!data) return { isOk: false, message: "Nothing to save yet." }
    setBusy(true)
    try {
      await clientApi.put(API.settings.letterTemplate(letterId), { name, data, is_active: isActive, page_design_id: pageDesignId ?? "", note })
      setDirty(false)
      loaded.refetch()
      return { isOk: true, message: "" }
    } catch (error) {
      return { isOk: false, message: messageFrom(error, "Could not save the letter.") }
    } finally {
      setBusy(false)
    }
  }, [data, name, isActive, pageDesignId, letterId, loaded])

  const selectedBlock = useMemo(() => data?.blocks.find(block => block.id === selectedId) ?? null, [data, selectedId])
  const mark = <T,>(setter: (value: T) => void) => (value: T) => { setter(value); setDirty(true) }

  return {
    letter: loaded.data, isLoading: loaded.loading, loadError: loaded.error, data, name, isActive, pageDesignId, selectedId, selectedBlock, isDirty, isBusy,
    reload: loaded.refetch, setSelectedId, setName: mark(setName), setActive: mark(setActive), setPageDesignId: mark(setPageDesignId),
    addBlock, moveBlock, duplicateBlock, removeBlock, updateProps, save,
  }
}
