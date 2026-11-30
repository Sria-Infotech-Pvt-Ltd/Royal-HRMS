"use client";

import { useState } from "react";
import { useToast } from "@/components/ToastProvider";
import { useT } from "@/hooks/useI18n";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { downloadCsv, employeesToCsv } from "@/lib/exportEmployeesCsv";
import type { ApiEmployee } from "@/app/dashboard/employees/_data";

// The largest page the server allows a holder of employees.export (EXPORT_MAX_PAGE_SIZE, backend/apps/accounts/views/
// employees_list.py). Each such page is audit-logged on the server.
const EXPORT_PAGE_SIZE = 1000;

interface EmployeePage { results: ApiEmployee[]; total_pages: number }

/** Every page of the (server-scoped) employee list, so a workforce over 1000 people is exported whole, not cut off. */
async function fetchAllEmployees(): Promise<ApiEmployee[]> {
  const rows: ApiEmployee[] = [];
  let totalPages = 1;
  for (let page = 1; page <= totalPages; page += 1) {
    const { data } = await clientApi.get<{ data: EmployeePage }>(API.employees.list, { params: { page, page_size: EXPORT_PAGE_SIZE } });
    rows.push(...(data.data?.results ?? []));
    totalPages = data.data?.total_pages ?? 1;
  }
  return rows;
}

/**
 * "Export report" on the Workforce dashboard: an immediate download of the full workforce snapshot (unfiltered), with the same
 * CSV columns the Employee Directory's own export produces (lib/exportEmployeesCsv.ts), so the two never drift apart.
 */
export function useWorkforceExport() {
  const t = useT();
  const { showToast } = useToast();
  const [isExporting, setIsExporting] = useState(false);

  async function exportReport() {
    setIsExporting(true);
    try {
      downloadCsv(employeesToCsv(await fetchAllEmployees()), `workforce-report-${new Date().toISOString().slice(0, 10)}.csv`);
      showToast(t("Workforce report exported."), "success");
    } catch {
      showToast(t("Could not export the workforce report. Please try again."), "error");
    } finally {
      setIsExporting(false);
    }
  }

  return { isExporting, exportReport };
}
