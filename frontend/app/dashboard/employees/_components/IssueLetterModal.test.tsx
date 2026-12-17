// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

const issue = vi.fn()
const preview = vi.fn()
vi.mock("@/hooks/useEmployeeLetters", () => ({
  useEmployeeLetters: () => ({
    isLoading: false, error: null, issue, preview, download: vi.fn(),
    payload: { available: [{ code: "relieving-letter", name: "Relieving letter", letter_type: "relieving" }], results: [], count: 0 },
  }),
}))
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast: vi.fn() }) }))

import IssueLetterModal from "./IssueLetterModal"

beforeEach(() => { issue.mockReset().mockResolvedValue({ isOk: true, message: "ok" }); preview.mockReset().mockResolvedValue({ isOk: true, message: "" }) })
afterEach(() => { cleanup() })

describe("IssueLetterModal", () => {
  it("issues the chosen letter and emails it when asked", async () => {
    render(<IssueLetterModal employeeId="E1" employeeName="Asha" employeeEmail="asha@example.com" onClose={() => undefined} />)
    fireEvent.click(screen.getByText("Issue letter"))
    await waitFor(() => expect(issue).toHaveBeenCalledWith("relieving-letter", "", true))
  })

  it("does not email when the box is cleared, and previews without issuing", async () => {
    render(<IssueLetterModal employeeId="E1" employeeName="Asha" employeeEmail="asha@example.com" onClose={() => undefined} />)
    fireEvent.click(screen.getByRole("checkbox"))
    fireEvent.click(screen.getByText("Issue letter"))
    await waitFor(() => expect(issue).toHaveBeenCalledWith("relieving-letter", "", false))
    fireEvent.click(screen.getByText("Preview PDF"))
    await waitFor(() => expect(preview).toHaveBeenCalled())
  })

  it("cannot email an employee without an address", () => {
    render(<IssueLetterModal employeeId="E1" employeeName="Asha" employeeEmail="" onClose={() => undefined} />)
    expect((screen.getByRole("checkbox") as HTMLInputElement).disabled).toBe(true)
  })
})
