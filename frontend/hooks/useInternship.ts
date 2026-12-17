import { useCallback, useState } from "react"
import clientApi from "@/lib/clientApi"
import { API } from "@/lib/api/endpoints"
import { useFetch } from "@/hooks/useFetch"
import { usePermission } from "@/hooks/usePermission"
import type { InternAttentionPage, InternshipOutcome } from "@/types/internship"

function outcomeFrom(error: unknown, fallback: string): InternshipOutcome {
  const message = (error as { response?: { data?: { message?: string } } })?.response?.data?.message ?? fallback
  return { isOk: false, message }
}

/**
 * Interns whose internship is overdue or ending soon, plus the three things HR can do: set the period, convert to employee, end the
 * internship. Nothing happens by itself; each action also reports whether every letter really went out.
 */
export function useInternship(onChanged?: () => void) {
  const canDecide = usePermission("employees.confirm")
  const attention = useFetch<InternAttentionPage>(canDecide ? API.employees.internshipAttention : null)
  const [isBusy, setBusy] = useState(false)

  const run = useCallback(async (url: string, body: Record<string, unknown>, fallback: string): Promise<InternshipOutcome> => {
    setBusy(true)
    try {
      const response = await clientApi.post<{ message?: string }>(url, body)
      attention.refetch()
      onChanged?.()
      return { isOk: true, message: response.data.message ?? "" }
    } catch (error) {
      return outcomeFrom(error, fallback)
    } finally {
      setBusy(false)
    }
  }, [attention, onChanged])

  const setPeriod = useCallback((code: string, months: number) =>
    run(API.employees.internshipPeriod(code), { months }, "Could not save the internship period."), [run])
  const convert = useCallback((code: string) =>
    run(API.employees.internshipConvert(code), {}, "Could not convert this intern."), [run])
  const end = useCallback((code: string) =>
    run(API.employees.internshipEnd(code), {}, "Could not end this internship."), [run])

  return { canDecide, rows: attention.data?.results ?? [], isBusy, setPeriod, convert, end }
}
