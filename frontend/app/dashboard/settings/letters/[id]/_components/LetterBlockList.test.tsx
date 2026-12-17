// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import type { LetterBlock } from "@/types/letter"
import LetterBlockList from "./LetterBlockList"

const blocks: LetterBlock[] = [
  { id: "a", type: "heading", props: { text: "Appointment" } },
  { id: "b", type: "paragraph", props: { html: "<p>Dear Asha</p>" } },
]

function setup() {
  const handlers = { onSelect: vi.fn(), onAdd: vi.fn(), onMove: vi.fn(), onDuplicate: vi.fn(), onRemove: vi.fn() }
  render(<LetterBlockList blocks={blocks} selectedId="a" {...handlers} />)
  return handlers
}

afterEach(() => { cleanup() })

describe("LetterBlockList", () => {
  it("adds a block from the palette", () => {
    const handlers = setup()
    fireEvent.click(screen.getByText("Salary table"))
    expect(handlers.onAdd).toHaveBeenCalledWith("salary_table")
  })

  it("moves and removes blocks", () => {
    const handlers = setup()
    fireEvent.click(screen.getAllByLabelText("Move down")[0])
    expect(handlers.onMove).toHaveBeenCalledWith(0, 1)
    fireEvent.click(screen.getAllByLabelText("Delete")[1])
    expect(handlers.onRemove).toHaveBeenCalledWith("b")
  })

  it("selects a block and shows a short preview", () => {
    const handlers = setup()
    expect(screen.getByText("Dear Asha")).toBeTruthy()
    fireEvent.click(screen.getByText("Dear Asha"))
    expect(handlers.onSelect).toHaveBeenCalledWith("b")
  })
})
