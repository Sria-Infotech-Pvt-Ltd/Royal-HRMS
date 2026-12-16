"use client";

import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";

export interface DownloadFileResult {
  success:  boolean;
  message?: string;
}

// Shared blob-download helper for authenticated file endpoints (sample
// import templates, exports, ...) — same clientApi.get(url, { responseType:
// "blob" }) pattern already used for attendance's "Export CSV", factored out
// now that three sample-download endpoints need the identical flow.
export async function downloadBlobFile(
  url:      string,
  params:   Record<string, string>,
  filename: string,
): Promise<DownloadFileResult> {
  try {
    const response = await clientApi.get(url, { params, responseType: "blob" });
    const blobUrl = URL.createObjectURL(new Blob([response.data]));
    const link = document.createElement("a");
    link.href = blobUrl;
    link.download = filename;
    link.click();
    URL.revokeObjectURL(blobUrl);
    return { success: true };
  } catch (err: unknown) {
    const message = (err as { message?: string })?.message ?? "Failed to download file.";
    return { success: false, message };
  }
}

/** Same as downloadBlobFile, for endpoints that take a JSON body (POST) —
 *  e.g. the Employee export, whose selection can be too long for a URL.
 *  Errors carry the backend's message (clientApi reads JSON out of blob errors). */
export async function postDownloadBlobFile(
  url:      string,
  body:     unknown,
  filename: string,
): Promise<DownloadFileResult> {
  try {
    const response = await clientApi.post(url, body, { responseType: "blob", timeout: 120000 });
    const blobUrl = URL.createObjectURL(new Blob([response.data]));
    const link = document.createElement("a");
    link.href = blobUrl;
    link.download = filename;
    link.click();
    URL.revokeObjectURL(blobUrl);
    return { success: true };
  } catch (err: unknown) {
    const message = (err as { message?: string })?.message ?? "Failed to download file.";
    return { success: false, message };
  }
}

/** Payslip PDF (private storage, served only through the authenticated API). */
export function downloadPayslipPdf(
  payslip: { id: string; employee_id_code?: string | null; cycle_start: string },
): Promise<DownloadFileResult> {
  const name = `Payslip_${payslip.employee_id_code || "employee"}_${payslip.cycle_start.slice(0, 7)}.pdf`;
  return downloadBlobFile(API.payroll.payslipPdf(payslip.id), {}, name);
}
