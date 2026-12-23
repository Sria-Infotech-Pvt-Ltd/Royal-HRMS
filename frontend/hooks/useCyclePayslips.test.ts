import { describe, expect, it } from "vitest";
import { loadAllPayslips } from "./useCyclePayslips";
import type { EmployeePayslip } from "@/types/payroll";

describe("loadAllPayslips", () => {
  it("loads every page of a run's payslips (not only the first 20)", async () => {
    const slips = Array.from({ length: 232 }, (_, i) => ({ id: `p${i}` }) as unknown as EmployeePayslip);
    const urls: string[] = [];
    const get = async (url: string) => {
      urls.push(url);
      const page = Number(new URL(url, "http://x").searchParams.get("page"));
      return { data: { data: { results: slips.slice((page - 1) * 100, page * 100), count: 232, total_pages: 3 } } };
    };
    const result = await loadAllPayslips(get, "c1");
    expect(result.count).toBe(232);
    expect(result.results.map(p => p.id)).toEqual(slips.map(p => p.id));
    expect(urls).toEqual([1, 2, 3].map(n => `/payroll/cycles/c1/payslips/?page=${n}&page_size=100`));
  });
});
