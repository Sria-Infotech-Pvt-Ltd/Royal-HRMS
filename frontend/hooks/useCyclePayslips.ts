import { useCallback, useEffect, useRef, useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { EmployeePayslip } from "@/types/payroll";

interface PayslipPage { results: EmployeePayslip[]; count: number; total_pages?: number; }

/** Page size per request — the server's maximum for paged lists (core/pagination.py). */
const PAGE_SIZE = 100;

type Get = (url: string) => Promise<{ data?: { data?: PayslipPage } }>;

/** All pages of a run's payslips, in order. `keepGoing` stops early when the caller moved on. */
export async function loadAllPayslips(get: Get, cycleId: string, keepGoing: () => boolean = () => true) {
  const all: EmployeePayslip[] = [];
  let page = 1;
  let pages = 1;
  let count = 0;
  do {
    const r = await get(`${API.payroll.cyclePayslips(cycleId)}?page=${page}&page_size=${PAGE_SIZE}`);
    const d = r.data?.data;
    all.push(...(d?.results ?? []));
    count = d?.count ?? all.length;
    pages = d?.total_pages ?? Math.ceil(count / PAGE_SIZE);
    page += 1;
  } while (page <= pages && keepGoing());
  return { results: all, count };
}

/**
 * Every payslip of a payroll run. The payslips endpoint is paged (20 by default), so
 * a single request showed only the first 20 employees and totals covered only them;
 * this loads all pages. Same shape as useFetch<{results, count}> so the run steps keep
 * their totals, checks and refetch unchanged. Tables page the rows on screen (TablePager).
 */
export function useCyclePayslips(cycleId: string | null) {
  const [data, setData] = useState<{ results: EmployeePayslip[]; count: number } | null>(null);
  const [loading, setLoading] = useState<boolean>(!!cycleId);
  const [error, setError] = useState<string | null>(null);
  const ticket = useRef(0);

  const run = useCallback(async () => {
    if (!cycleId) { setData(null); setLoading(false); return; }
    const mine = ++ticket.current;
    setLoading(true);
    setError(null);
    try {
      const result = await loadAllPayslips(url => clientApi.get<{ data: PayslipPage }>(url), cycleId,
                                           () => mine === ticket.current);
      if (mine === ticket.current) setData(result);
    } catch (e) {
      if (mine === ticket.current) {
        setError((e as { response?: { data?: { message?: string } } })?.response?.data?.message
          ?? "Payslips could not be loaded.");
      }
    } finally {
      if (mine === ticket.current) setLoading(false);
    }
  }, [cycleId]);

  useEffect(() => { run(); }, [run]);

  return { data, loading, error, refetch: run };
}
