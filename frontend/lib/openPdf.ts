// Opens a PDF the API returned in a new tab. A failed request also arrives as a file, so its message is read out of it.
import clientApi from "@/lib/clientApi";

/** "" when the PDF opened; otherwise the message to show. `body` makes it a POST. */
export async function openPdf(url: string, fallback: string, body?: Record<string, unknown>): Promise<string> {
  try {
    const response = body
      ? await clientApi.post<Blob>(url, body, { responseType: "blob" })
      : await clientApi.get<Blob>(url, { responseType: "blob" });
    const objectUrl = URL.createObjectURL(response.data);
    window.open(objectUrl, "_blank", "noopener");
    setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
    return "";
  } catch (error: unknown) {
    const blob = (error as { response?: { data?: unknown } })?.response?.data;
    if (!(blob instanceof Blob)) return fallback;
    try { return (JSON.parse(await blob.text()) as { message?: string }).message ?? fallback; } catch { return fallback; }
  }
}
