// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
import PdfCropModal from "./PdfCropModal"

vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string) => text }))
vi.mock("@/hooks/usePdfImport", () => ({
  usePdfImport: () => ({ preview: null, isBusy: false, error: "", choose: vi.fn(), create: vi.fn() }),
}))

describe("PdfCropModal", () => {
  afterEach(() => { cleanup() })

  it("asks for a PDF first and cannot create until one is chosen", () => {
    render(<PdfCropModal onClose={vi.fn()} onCreated={vi.fn()} />)
    expect(screen.getByLabelText("Choose a PDF")).toBeTruthy()
    expect((screen.getByText("Create page design") as HTMLButtonElement).disabled).toBe(true)
  })
})
