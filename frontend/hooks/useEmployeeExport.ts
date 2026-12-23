"use client";

// Employee Directory > Export Excel: the fields to choose from, and the download. Both take the directory's current filters, so
// the file holds the people the table shows (with submitted or completed onboarding). The server builds the file.

import { useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { parseApiError } from "@/lib/apiError";
import { downloadBlob, filenameFromDisposition } from "@/lib/downloadBlob";
import type { EmployeeExportCatalogue } from "@/types/employeeExport";

export function useEmployeeExport(filters: Record<string, string>) {
  const t = useT();
  const query = new URLSearchParams(filters).toString();
  const { data: catalogue, loading, error: loadError, refetch } =
    useFetch<EmployeeExportCatalogue>(`${API.employees.exportFields}${query ? `?${query}` : ""}`);
  const [isExporting, setIsExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  /** True when the file was downloaded; otherwise see `exportError`. */
  async function download(fields: string[]): Promise<boolean> {
    setIsExporting(true);
    setExportError(null);
    try {
      const response = await clientApi.post<Blob>(API.employees.export, { fields }, { params: filters, responseType: "blob", timeout: 120_000 });
      const header = response.headers["content-disposition"] as string | undefined;   // axios types header values loosely
      downloadBlob(response.data, filenameFromDisposition(header, `employee-directory-${new Date().toISOString().slice(0, 10)}.xlsx`));
      return true;
    } catch (err: unknown) {
      setExportError(parseApiError(err, t("Could not export the employee directory. Please try again.")).message);
      return false;
    } finally {
      setIsExporting(false);
    }
  }

  return { catalogue, loading, loadError, refetch, download, isExporting, exportError };
}
