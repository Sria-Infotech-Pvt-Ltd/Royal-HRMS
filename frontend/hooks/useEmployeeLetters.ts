import { useCallback } from "react"
import clientApi from "@/lib/clientApi"
import { API } from "@/lib/api/endpoints"
import { useFetch } from "@/hooks/useFetch"
import type { EmployeeLettersPayload, IssueOutcome } from "@/types/letter"

function messageFrom(error: unknown, fallback: string): string {
  return (error as { response?: { data?: { message?: string } } })?.response?.data?.message ?? fallback
}

async function readBlobMessage(error: unknown, fallback: string): Promise<string> {
  const blob = (error as { response?: { data?: unknown } })?.response?.data
  if (blob instanceof Blob) {
    try { return (JSON.parse(await blob.text()) as { message?: string }).message ?? fallback } catch { return fallback }
  }
  return messageFrom(error, fallback)
}

function open(blob: Blob): void {
  const url = URL.createObjectURL(blob)
  window.open(url, "_blank", "noopener")
  setTimeout(() => URL.revokeObjectURL(url), 60_000)
}

/** The letters HR can issue to one employee, the ones already issued, and the actions: preview, issue (and email), download. */
export function useEmployeeLetters(employeeId: string) {
  const list = useFetch<EmployeeLettersPayload>(API.employees.letters(employeeId))

  const preview = useCallback(async (code: string, lastWorkingDate: string): Promise<IssueOutcome> => {
    try {
      const response = await clientApi.post<Blob>(API.employees.letterPreview(employeeId, code), { values: { last_working_date: lastWorkingDate } }, { responseType: "blob" })
      open(response.data)
      return { isOk: true, message: "" }
    } catch (error) {
      return { isOk: false, message: await readBlobMessage(error, "The preview could not be drawn.") }
    }
  }, [employeeId])

  const issue = useCallback(async (code: string, lastWorkingDate: string, sendEmail: boolean): Promise<IssueOutcome> => {
    try {
      const response = await clientApi.post<{ message?: string }>(API.employees.letterIssue(employeeId, code), { send_email: sendEmail, values: { last_working_date: lastWorkingDate } })
      list.refetch()
      return { isOk: true, message: response.data.message ?? "" }
    } catch (error) {
      return { isOk: false, message: messageFrom(error, "The letter could not be issued.") }
    }
  }, [employeeId, list])

  const download = useCallback(async (issuedId: string): Promise<IssueOutcome> => {
    try {
      const response = await clientApi.get<Blob>(API.employees.issuedLetter(employeeId, issuedId), { responseType: "blob" })
      open(response.data)
      return { isOk: true, message: "" }
    } catch (error) {
      return { isOk: false, message: await readBlobMessage(error, "The letter could not be opened.") }
    }
  }, [employeeId])

  return { payload: list.data, isLoading: list.loading, error: list.error, preview, issue, download }
}
