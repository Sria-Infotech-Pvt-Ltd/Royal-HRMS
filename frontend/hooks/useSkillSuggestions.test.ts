// @vitest-environment jsdom
import { cleanup, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { API } from "@/lib/api/endpoints";

const fetched = vi.fn();
vi.mock("@/hooks/useFetch", () => ({ useFetch: (url: string | null) => { fetched(url); return { data: { results: ["Selenium"] } }; } }));

import { useSkillSuggestions } from "./useSkillSuggestions";

afterEach(() => { cleanup(); fetched.mockReset(); });
const lastUrl = () => fetched.mock.lastCall?.[0] as string | null;

describe("useSkillSuggestions", () => {
  it("asks for the job title and the skills already chosen, and for nothing while the box is closed", () => {
    const { result, rerender } = renderHook(({ isEnabled }) => useSkillSuggestions("", { isEnabled, jobTitle: "Lead — Cloud & DevOps", chosen: ["C++", "CI/CD"] }), { initialProps: { isEnabled: false } });
    expect([lastUrl(), result.current]).toEqual([null, []]);
    rerender({ isEnabled: true });
    const params = new URLSearchParams(lastUrl()?.split("?")[1]);
    expect(lastUrl()?.startsWith(`${API.employees.skillSuggestions}?`)).toBe(true);
    expect([params.get("q"), params.get("role"), params.getAll("having")]).toEqual(["", "Lead — Cloud & DevOps", ["C++", "CI/CD"]]);
    expect(result.current).toEqual(["Selenium"]);
  });

  it("keeps the address short for somebody with very many skills", () => {
    renderHook(() => useSkillSuggestions("", { isEnabled: true, chosen: Array.from({ length: 50 }, (_, index) => `${index}`.padEnd(150, "x")) }));
    expect(lastUrl()?.length).toBeLessThan(2000);
  });
});
