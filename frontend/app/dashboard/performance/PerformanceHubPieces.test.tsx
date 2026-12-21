// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import PerformanceHeader, { type HubTab } from "./_components/PerformanceHeader"
import StageFunnel from "./_components/StageFunnel"
import CyclesTab from "./_components/CyclesTab"
import { stageCounts } from "@/lib/performanceHub"
import type { ApiCycle } from "@/types/performanceHub"

afterEach(cleanup)

const cycle = (over: Partial<ApiCycle> = {}): ApiCycle => ({
  id: "c1", name: "Q4 2026", cycle_type: "quarterly", period_start: "2026-10-01", period_end: "2026-12-31",
  self_review_due: "2026-11-15", manager_review_due: "2026-12-01", hr_calibration_due: null, publication_date: null, status: "draft",
  branches: [], departments: [], employee_types: [], selected_employees: [], min_service_days: 0, template: null, template_name: "",
  requires_final_approval: true, allow_qualitative_review: true, allow_disagreement: true, launched_at: null, review_count: 0, ...over,
})
const today = new Date(2026, 10, 10)

describe("the hub's header and tabs", () => {
  const tabs: HubTab[] = ["overview", "queue", "cycles"]
  const props = { tab: "overview" as const, tabs, onTab: vi.fn(), onBack: vi.fn(), badges: { queue: 3, cycles: 2 } }

  it("offers a Back button and calls it", () => {
    const onBack = vi.fn()
    render(<PerformanceHeader {...props} onBack={onBack} />)
    fireEvent.click(screen.getByRole("button", { name: /Back/ }))
    expect(onBack).toHaveBeenCalledTimes(1)
  })

  it("has no New review cycle button at the top", () => {
    render(<PerformanceHeader {...props} />)
    expect(screen.queryByRole("button", { name: /New review cycle/ })).toBeNull()
  })

  it("has the sections it is given, marks the open one, and switches when one is clicked", () => {
    const onTab = vi.fn()
    render(<PerformanceHeader {...props} tabs={["overview", "queue", "approvals", "cycles", "settings"]} onTab={onTab} />)
    expect(screen.getAllByRole("tab")).toHaveLength(5)
    expect(screen.getByRole("tab", { name: /Overview/ }).getAttribute("aria-selected")).toBe("true")
    fireEvent.click(screen.getByRole("tab", { name: /Review queue/ }))
    expect(onTab).toHaveBeenCalledWith("queue")
  })

  it("shows how many reviews wait for HR on the queue tab", () => {
    render(<PerformanceHeader {...props} />)
    expect(screen.getByRole("tab", { name: /Review queue/ }).textContent).toContain("3")
  })

  it("shows no tab bar when only one section is open to this user", () => {
    render(<PerformanceHeader {...props} tabs={["overview"]} />)
    expect(screen.queryAllByRole("tab")).toHaveLength(0)
  })
})

describe("the review funnel", () => {
  const counts = stageCounts({ not_started: 4, hr_calibration: 2, acknowledged: 1, cancelled: 5 })

  it("leaves cancelled appraisals out of the total", () => {
    expect(counts.total).toBe(7)
  })

  it("opens exactly the reviews at a step when that step is clicked", () => {
    const onSelect = vi.fn()
    render(<StageFunnel counts={counts} onSelect={onSelect} />)
    fireEvent.click(screen.getByRole("button", { name: /To calibrate/ }))
    expect(onSelect).toHaveBeenCalledWith("hr_calibration")
  })

  it("does not let you open a step with nobody in it", () => {
    render(<StageFunnel counts={counts} onSelect={vi.fn()} />)
    expect((screen.getByRole("button", { name: /With manager/ }) as HTMLButtonElement).disabled).toBe(true)
  })

  it("says so when there are no reviews", () => {
    render(<StageFunnel counts={stageCounts({})} onSelect={vi.fn()} />)
    expect(screen.getByText(/No appraisals yet/)).toBeTruthy()
  })
})

describe("the cycles tab", () => {
  const base = { today, isLoading: false, busyId: null, error: "", onDismissError: vi.fn(), onCreate: vi.fn(), onLaunch: vi.fn(), onClose: vi.fn() }

  it("opens the eligibility preview before a draft cycle is launched", () => {
    const onLaunch = vi.fn()
    render(<CyclesTab {...base} cycles={[cycle()]} onLaunch={onLaunch} />)
    fireEvent.click(screen.getByRole("button", { name: /Preview and launch/ }))
    expect(onLaunch).toHaveBeenCalledWith("c1")
  })

  it("lets HR add newly eligible employees to an active cycle", () => {
    const onLaunch = vi.fn()
    render(<CyclesTab {...base} cycles={[cycle({ status: "active", review_count: 12 })]} onLaunch={onLaunch} />)
    fireEvent.click(screen.getByRole("button", { name: /Add newly eligible/ }))
    expect(onLaunch).toHaveBeenCalledWith("c1")
    expect(screen.getByText(/12 appraisals/)).toBeTruthy()
  })

  it("closes an active cycle, and offers nothing for a closed one", () => {
    const onClose = vi.fn()
    const { unmount } = render(<CyclesTab {...base} cycles={[cycle({ status: "active" })]} onClose={onClose} />)
    fireEvent.click(screen.getByRole("button", { name: /Close cycle/ }))
    expect(onClose).toHaveBeenCalledWith("c1")
    unmount()
    render(<CyclesTab {...base} cycles={[cycle({ status: "closed" })]} />)
    expect(screen.queryByRole("button", { name: /Preview and launch|Add newly eligible|Close cycle/ })).toBeNull()
    expect(screen.getByText(/cannot be reopened/)).toBeTruthy()
  })

  it("lists the active cycle before drafts and closed ones", () => {
    render(<CyclesTab {...base} cycles={[cycle({ id: "a", name: "Closed one", status: "closed" }), cycle({ id: "b", name: "Draft one" }), cycle({ id: "c", name: "Active one", status: "active" })]} />)
    const names = screen.getAllByRole("heading", { level: 3 }).map(node => node.textContent)
    expect(names).toEqual(["Active one", "Draft one", "Closed one"])
  })

  it("shows the reason a change was refused", () => {
    render(<CyclesTab {...base} cycles={[cycle()]} error={'"Q3" is already active — close it first.'} />)
    expect(screen.getByText(/already active/)).toBeTruthy()
  })

  it("invites you to create the first cycle", () => {
    const onCreate = vi.fn()
    render(<CyclesTab {...base} cycles={[]} onCreate={onCreate} />)
    fireEvent.click(screen.getByRole("button", { name: /New review cycle/ }))
    expect(onCreate).toHaveBeenCalledTimes(1)
  })
})
