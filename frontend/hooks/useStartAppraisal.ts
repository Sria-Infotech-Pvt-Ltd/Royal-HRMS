import { tr } from "@/lib/i18n/tr"
import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import clientApi from "@/lib/clientApi"
import { API } from "@/lib/api/endpoints"
import type { StartAppraisalPreview, StartScopeMode } from "@/types/performanceHub"

const PREVIEW_DELAY_MS = 250

export interface StartPerson { uuid: string; name: string; code: string }

function messageFrom(error: unknown, fallback: string): string {
  return (error as { response?: { data?: { message?: string } } })?.response?.data?.message ?? fallback
}

/**
 * HR "Start appraisal" for one cycle: the chosen scope (everyone, branches, or people), a live preview of what starting would do, and the
 * real start. The preview is asked for again whenever the scope changes; a slower, older answer never replaces a newer one.
 */
export function useStartAppraisal(cycleId: string) {
  const [mode, setMode] = useState<StartScopeMode>("all")
  const [branches, setBranches] = useState<string[]>([])
  const [people, setPeople] = useState<StartPerson[]>([])
  const [preview, setPreview] = useState<StartAppraisalPreview | null>(null)
  const [isLoading, setLoading] = useState(false)
  const [isStarting, setStarting] = useState(false)
  const [branchOptions, setBranchOptions] = useState<StartAppraisalPreview["branches"]>([])   // from the first answer, so the list stays while no branch is ticked
  const [result, setResult] = useState<StartAppraisalPreview | null>(null)
  const [error, setError] = useState("")
  const latest = useRef(0)

  const body = useMemo(() => ({ mode, branches: mode === "branch" ? branches : [], employee_ids: mode === "employees" ? people.map(person => person.uuid) : [] }), [mode, branches, people])
  const isScopeReady = mode === "all" || (mode === "branch" && branches.length > 0) || (mode === "employees" && people.length > 0)

  useEffect(() => {
    if (!isScopeReady) return
    const ticket = ++latest.current
    const timer = setTimeout(async () => {
      setLoading(true)
      try {
        const { data } = await clientApi.post<{ data: StartAppraisalPreview }>(API.performance.startAppraisal(cycleId), { ...body, dry_run: true })
        if (ticket === latest.current) { setPreview(data.data); setBranchOptions(data.data.branches); setError("") }
      } catch (caught: unknown) {
        if (ticket === latest.current) setError(messageFrom(caught, tr("Could not load the preview.")))
      } finally {
        if (ticket === latest.current) setLoading(false)
      }
    }, PREVIEW_DELAY_MS)
    return () => clearTimeout(timer)
  }, [cycleId, body, isScopeReady])

  const start = useCallback(async () => {
    setStarting(true)
    try {
      const { data } = await clientApi.post<{ data: StartAppraisalPreview }>(API.performance.startAppraisal(cycleId), { ...body, dry_run: false })
      setResult(data.data)
      setError("")
    } catch (caught: unknown) {
      setError(messageFrom(caught, tr("Could not start the appraisals.")))
    } finally {
      setStarting(false)
    }
  }, [cycleId, body])

  return {
    mode, setMode, branches, branchOptions, people, preview: isScopeReady ? preview : null, isLoading, isStarting, result, error, isScopeReady, start,
    toggleBranch: (name: string) => setBranches(current => (current.includes(name) ? current.filter(item => item !== name) : [...current, name])),
    addPerson: (person: StartPerson) => setPeople(current => (current.some(item => item.uuid === person.uuid) ? current : [...current, person])),
    removePerson: (uuid: string) => setPeople(current => current.filter(person => person.uuid !== uuid)),
  }
}
