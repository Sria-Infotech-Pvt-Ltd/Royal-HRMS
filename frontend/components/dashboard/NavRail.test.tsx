// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import NavRail from "./NavRail";
import type { OpenMenu } from "@/hooks/useOpenMenu";
import type { RailGroup } from "@/lib/navRail";

afterEach(cleanup);

const page = (id: string, label: string) => ({ id, icon: "ti-x", label, path: `/dashboard/${id}`, permission: null });
const groups: RailGroup[] = [
  { id: "home", label: "Home", icon: "ti-home", items: [page("dashboard", "Dashboard")] },
  { id: "time", label: "Time", icon: "ti-clock", items: [page("attendance", "Attendance"), page("leave", "Leave Management")] },
];
const menu = (openKey: string | null = null): OpenMenu => ({
  openKey, toggle: vi.fn(), switchTo: vi.fn(), hoverOpen: vi.fn(), hoverLeave: vi.fn(), press: vi.fn(), close: vi.fn(),
});

describe("the navigation rail", () => {
  it("opens a one-page section directly and marks the current section", () => {
    const onNavigate = vi.fn();
    render(<NavRail groups={groups} activeNavId="leave" menu={menu()} onNavigate={onNavigate} logoPath="/dashboard" />);
    fireEvent.click(screen.getByRole("button", { name: "Home" }));
    expect(onNavigate).toHaveBeenCalledWith("/dashboard/dashboard");
    expect(screen.getByRole("button", { name: "Time" }).className).toContain("on");
  });

  it("opens a fly-out for a section with several pages, whose rows open the page", () => {
    const openMenu = menu("rail-time");
    const onNavigate = vi.fn();
    render(<NavRail groups={groups} activeNavId={undefined} menu={openMenu} onNavigate={onNavigate} logoPath="/dashboard" />);
    fireEvent.click(screen.getByRole("button", { name: "Time" }), { detail: 1 });   // a mouse click
    expect(openMenu.press).toHaveBeenCalledWith("rail-time", false);
    fireEvent.click(screen.getByRole("menuitem", { name: "Leave Management" }));
    expect(onNavigate).toHaveBeenCalledWith("/dashboard/leave");
    expect(openMenu.close).toHaveBeenCalled();
  });

  it("opens the person's home screen from the logo (HR's is the HR Dashboard)", () => {
    const onNavigate = vi.fn();
    const { container } = render(<NavRail groups={groups} activeNavId={undefined} menu={menu()} onNavigate={onNavigate} logoPath="/dashboard/hr" />);
    const logo = container.querySelector<HTMLButtonElement>(".navrail-logo");
    expect(logo).not.toBeNull();
    if (logo) fireEvent.click(logo);
    expect(onNavigate).toHaveBeenCalledWith("/dashboard/hr");
  });
});
