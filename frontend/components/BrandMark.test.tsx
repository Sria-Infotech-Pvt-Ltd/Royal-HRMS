// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ data: null as { company_name: string | null; logo_url: string | null } | null, loading: false }));
vi.mock("@/hooks/useFetch", () => ({ useFetch: () => ({ data: state.data, loading: state.loading }) }));

import BrandLogo from "./BrandLogo";
import BrandMark from "./BrandMark";
import PoweredBy from "./PoweredBy";

beforeEach(() => { state.data = null; state.loading = false; localStorage.clear(); });
afterEach(cleanup);

describe("BrandMark (the top-left corner)", () => {
  it("shows the company's logo once one is set up in Company Info", () => {
    state.data = { company_name: "Sria Infotech", logo_url: "https://files.example/sria.png" };
    const { container } = render(<BrandMark />);
    const logo = screen.getByRole("img", { name: "Sria Infotech" });
    expect(logo.getAttribute("src")).toBe("https://files.example/sria.png");
    expect(container.querySelector(".sq")).toBeNull();
    expect(container.querySelector(".airamark-word")?.textContent).toBe("AIRA");   // the product wordmark beside the company logo
    expect(container.textContent).toContain("Your AI Resource Assistant");
  });

  it("shows the AIRA mark when the company has no logo", () => {
    state.data = { company_name: "Sria Infotech", logo_url: null };
    const { container } = render(<BrandMark />);
    expect(container.querySelector(".sq svg")).toBeTruthy();
    expect(container.textContent).toContain("AIRA");
    expect(screen.queryByRole("img")).toBeNull();
  });

  it("remembers the company logo, and shows it at once next time even while the request is still loading or has failed", () => {
    state.data = { company_name: "Sria Infotech", logo_url: "https://files.example/sria.png" };
    render(<BrandMark />);
    cleanup();
    state.data = null;
    state.loading = true;   // the next page load: nothing back from the server yet
    render(<BrandMark />);
    expect(screen.getByRole("img", { name: "Sria Infotech" }).getAttribute("src")).toBe("https://files.example/sria.png");
    cleanup();
    state.loading = false;  // or the request failed
    render(<BrandMark />);
    expect(screen.getByRole("img", { name: "Sria Infotech" })).toBeTruthy();
  });

  it("forgets the logo once the company removes it, and ignores a remembered value that is not a picture address", () => {
    state.data = { company_name: "Sria Infotech", logo_url: "https://files.example/sria.png" };
    render(<BrandMark />);
    cleanup();
    state.data = { company_name: "Sria Infotech", logo_url: null };   // the server now says there is no logo
    render(<BrandMark />);
    cleanup();
    state.data = null;
    render(<BrandMark />);
    expect(screen.queryByRole("img")).toBeNull();
    cleanup();
    localStorage.setItem("aira_company_branding", JSON.stringify({ name: "X", logo: "javascript:alert(1)" }));
    render(<BrandMark />);
    expect(screen.queryByRole("img")).toBeNull();
  });

  it("holds its place, hidden, while the first answer loads, so the wrong logo never flashes", () => {
    state.loading = true;
    const { container } = render(<BrandMark />);
    const corner = container.querySelector(".brandmark") as HTMLElement;
    expect(corner.style.visibility).toBe("hidden");
    expect(corner.getAttribute("aria-hidden")).toBe("true");
  });
});

describe("BrandLogo (the sign-up pages)", () => {
  it("is the company logo when there is one, the AIRA mark when there is not", () => {
    state.data = { company_name: "Sria Infotech", logo_url: "https://files.example/sria.png" };
    const { rerender } = render(<BrandLogo height={34} />);
    expect(screen.getByRole("img", { name: "Sria Infotech" }).getAttribute("src")).toBe("https://files.example/sria.png");
    state.data = { company_name: null, logo_url: null };
    rerender(<BrandLogo height={34} />);
    expect(screen.getByRole("img", { name: "AIRA" }).getAttribute("src")).toBe("/logo-icon.png");
  });
});

describe("PoweredBy", () => {
  it("names the product and shows its mark", () => {
    const { container } = render(<PoweredBy />);
    expect(container.textContent).toContain("Powered by AIRA");
    expect(container.querySelector("img")?.getAttribute("src")).toBe("/logo-icon.png");
  });
});
