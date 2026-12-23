// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import CoverAreasModal from "./CoverAreasModal"

vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string, values?: Record<string, string | number>) => (values ? text.replace(/\{(\w+)\}/g, (_m, key: string) => String(values[key])) : text) }))

describe("CoverAreasModal", () => {
  afterEach(() => { cleanup() })

  it("lists the boxes it was given, lets one be removed, and applies the rest", () => {
    const onApply = vi.fn()
    render(<CoverAreasModal imageUrl="/art.png" onClose={vi.fn()} onApply={onApply}
      covers={[{ x: 0.1, y: 0.1, w: 0.3, h: 0.1, colour: "" }, { x: 0.5, y: 0.5, w: 0.2, h: 0.1, colour: "#ffffff" }]} />)
    expect(screen.getByText("Box 2")).toBeTruthy()
    fireEvent.click(screen.getAllByLabelText("Delete")[0])
    fireEvent.click(screen.getByText("Apply"))
    expect(onApply).toHaveBeenCalledWith([{ x: 0.5, y: 0.5, w: 0.2, h: 0.1, colour: "#ffffff" }])
  })
})
