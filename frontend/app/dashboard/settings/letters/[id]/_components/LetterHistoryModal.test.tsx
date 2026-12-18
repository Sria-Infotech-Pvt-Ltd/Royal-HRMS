// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

const view = vi.fn()
const restore = vi.fn()
const confirmDialog = vi.fn()
vi.mock("@/hooks/useLetterVersions", () => ({
  useLetterVersions: () => ({
    isLoading: false, error: null, view, restore,
    payload: { current: 3, versions: [
      { number: 3, note: "", created_at: "2026-12-18T10:00:00Z", created_by: "HR User" },
      { number: 2, note: "Starter wording", created_at: "2026-12-17T10:00:00Z", created_by: "" },
    ] },
  }),
}))
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast: vi.fn() }) }))
vi.mock("@/components/DialogProvider", () => ({ useConfirm: () => confirmDialog }))

import LetterHistoryModal from "./LetterHistoryModal"

beforeEach(() => {
  view.mockReset().mockResolvedValue({ isOk: true, message: "" })
  restore.mockReset().mockResolvedValue({ isOk: true, message: "" })
  confirmDialog.mockReset().mockResolvedValue(true)
})
afterEach(() => { cleanup() })

describe("LetterHistoryModal", () => {
  it("offers Restore only for older versions", () => {
    render(<LetterHistoryModal letterId="L1" hasUnsavedChanges={false} onRestored={() => undefined} onClose={() => undefined} />)
    expect(screen.getAllByText("Restore")).toHaveLength(1)
    expect(screen.getAllByText("View PDF")).toHaveLength(2)
  })

  it("restores after confirming and tells the editor to reload", async () => {
    const onRestored = vi.fn()
    render(<LetterHistoryModal letterId="L1" hasUnsavedChanges onRestored={onRestored} onClose={() => undefined} />)
    fireEvent.click(screen.getByText("Restore"))
    await waitFor(() => expect(restore).toHaveBeenCalledWith(2))
    expect(String(confirmDialog.mock.calls[0][0])).toContain("unsaved")
    await waitFor(() => expect(onRestored).toHaveBeenCalled())
  })

  it("does nothing when the person declines", async () => {
    confirmDialog.mockResolvedValue(false)
    render(<LetterHistoryModal letterId="L1" hasUnsavedChanges={false} onRestored={() => undefined} onClose={() => undefined} />)
    fireEvent.click(screen.getByText("Restore"))
    await waitFor(() => expect(confirmDialog).toHaveBeenCalled())
    expect(restore).not.toHaveBeenCalled()
  })
})
