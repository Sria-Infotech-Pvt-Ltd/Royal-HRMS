/** The API's own message from an axios error, or the fallback. */
export function apiMessage(err: unknown, fallback: string): string {
  return (err as { response?: { data?: { message?: string } } })?.response?.data?.message || fallback;
}

/** The field the API flagged on a 400, if any. */
export function apiField(err: unknown): string {
  return (err as { response?: { data?: { data?: { field?: string } } } })?.response?.data?.data?.field || "";
}
