"use client";

import { useState } from "react";
import { useToast } from "@/components/ToastProvider";
import { useT } from "@/hooks/useI18n";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { downloadCsv, employeesToCsv } from "@/lib/exportEmployeesCsv";
import type { ApiEmployee } from "@/app/dashboard/employees/_data";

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
      const { data } = await clientApi.get<{ data: { results: ApiEmployee[] } }>(API.employees.list, { params: { page: 1, page_size: 1000 } });
      downloadCsv(employeesToCsv(data.data?.results ?? []), `workforce-report-${new Date().toISOString().slice(0, 10)}.csv`);
      showToast(t("Workforce report exported."), "success");
    } catch {
      showToast(t("Could not export the workforce report. Please try again."), "error");
    } finally {
      setIsExporting(false);
    }
  }

  return { isExporting, exportReport };
}
