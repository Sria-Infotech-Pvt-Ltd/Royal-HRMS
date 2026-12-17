// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import type { LayoutBlock } from "@/types/emailLayout"
import BlockList from "./BlockList"

const blocks: LayoutBlock[] = [
  { id: "a", type: "heading", props: { text: "Welcome" } },
  { id: "b", type: "text", props: { html: "<p>Hello there</p>" } },
]

function setup() {
  const handlers = { onSelect: vi.fn(), onMove: vi.fn(), onAdd: vi.fn(), onDuplicate: vi.fn(), onRemove: vi.fn() }
  render(<BlockList blocks={blocks} selectedId="a" {...handlers} />)
  return handlers
}

afterEach(() => { cleanup() })

describe("BlockList", () => {
  it("shows a short preview of each block", () => {
    setup()
    expect(screen.getByText("Welcome")).toBeTruthy()
    expect(screen.getByText("Hello there")).toBeTruthy()
  })

  it("moves, duplicates and removes through the row buttons", () => {
    const handlers = setup()
    fireEvent.click(screen.getAllByLabelText("Move down")[0])
    expect(handlers.onMove).toHaveBeenCalledWith(0, 1)
    fireEvent.click(screen.getAllByLabelText("Duplicate")[1])
    expect(handlers.onDuplicate).toHaveBeenCalledWith("b")
    fireEvent.click(screen.getAllByLabelText("Delete")[0])
    expect(handlers.onRemove).toHaveBeenCalledWith("a")
  })

  it("cannot move the first block up or the last block down", () => {
    setup()
    expect((screen.getAllByLabelText("Move up")[0] as HTMLButtonElement).disabled).toBe(true)
    expect((screen.getAllByLabelText("Move down")[1] as HTMLButtonElement).disabled).toBe(true)
  })
})
