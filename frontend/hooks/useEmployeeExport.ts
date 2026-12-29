"use client";

// Employee Directory > Export Excel: the fields to choose from, and the download. The file holds every employee the table lists
// with its current filters, on all pages, in the same order. The server builds it and checks the fields and filters again.

import { useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { parseApiError } from "@/lib/apiError";
import { downloadBlob, filenameFromDisposition } from "@/lib/downloadBlob";
import type { EmployeeExportCatalogue, EmployeeExportRequest } from "@/types/employeeExport";

export function useEmployeeExport(request: EmployeeExportRequest) {
  const t = useT();
  const { data: catalogue, loading, error: loadError, refetch } = useFetch<EmployeeExportCatalogue>(API.employees.exportFields);
  const [isExporting, setIsExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  /** True when the file was downloaded; otherwise see `exportError`. */
  async function download(fields: string[]): Promise<boolean> {
    setIsExporting(true);
    setExportError(null);
    try {
      const response = await clientApi.post<Blob>(API.employees.export, { fields, ...request }, { responseType: "blob", timeout: 120_000 });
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
