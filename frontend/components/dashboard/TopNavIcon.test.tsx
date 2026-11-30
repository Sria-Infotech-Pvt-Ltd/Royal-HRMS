// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import TopNavIcon from "./TopNavIcon";

afterEach(cleanup);

describe("TopNavIcon", () => {
  it("draws every top-bar section's icon with its own gradients", () => {
    for (const name of ["dashboard", "announcements", "recruitment", "workforce", "time-pay", "hr-ops", "system"]) {
      const { container } = render(<TopNavIcon name={name} />);
      expect(container.querySelector("svg.navicon"), name).toBeTruthy();
      expect(container.querySelectorAll("linearGradient")).toHaveLength(2);
      cleanup();
    }
  });

  it("gives two icons on one page different gradient ids", () => {
    const { container } = render(<><TopNavIcon name="dashboard" /><TopNavIcon name="system" /></>);
    const ids = Array.from(container.querySelectorAll("linearGradient")).map(gradient => gradient.id);
    expect(new Set(ids).size).toBe(4);
    expect(ids.every(id => !id.includes(":"))).toBe(true);
  });

  it("uses the section's icon for a page shown as a direct link, and the dashboard icon for the role dashboards", () => {
    expect(render(<TopNavIcon name="employees" />).container.querySelector("svg.navicon")).toBeTruthy();   // Workforce
    cleanup();
    expect(render(<TopNavIcon name="hr-dashboard" />).container.querySelector("svg.navicon")).toBeTruthy();
    cleanup();
    expect(render(<TopNavIcon name="not-a-page" />).container.innerHTML).toBe("");
  });
});
