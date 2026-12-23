// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
import CertificateFromFileModal from "./CertificateFromFileModal"

vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string) => text }))
vi.mock("@/hooks/useCertificateFromFile", () => ({ useCertificateFromFile: () => ({ isBusy: false, error: "", create: vi.fn() }) }))

describe("CertificateFromFileModal", () => {
  afterEach(() => { cleanup() })

  it("cannot create until a file is chosen", () => {
    render(<CertificateFromFileModal onClose={vi.fn()} onCreated={vi.fn()} />)
    expect(screen.getByLabelText("Choose a PDF or image")).toBeTruthy()
    expect((screen.getByText("Create certificate design") as HTMLButtonElement).disabled).toBe(true)
  })
})
